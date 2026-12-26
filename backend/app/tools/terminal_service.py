import asyncio
import os
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass

from app.core.errors import AppError
from app.core.logging import redact_secrets
from app.tools.fs_service import resolve_project_path

MAX_OUTPUT_BYTES = 64 * 1024
DEFAULT_TIMEOUT_SEC = 60
MAX_TIMEOUT_SEC = 300

_FORBIDDEN_SUBSTRINGS = ("&&", "||", "&", ";", "|", ">", "<", "`", "$(", "%", "\r", "\n")
_BLOCKED_EXES = frozenset(
    {
        "format",
        "diskpart",
        "shutdown",
        "reg",
        "net",
        "netsh",
        "runas",
        "bcdedit",
        "cipher",
        "takeown",
        "icacls",
        "cmd",
        "powershell",
        "pwsh",
        "sh",
        "bash",
        "wsl",
        "mshta",
        "cscript",
        "wscript",
        "certutil",
        "bitsadmin",
        "sc",
        "schtasks",
        "taskkill",
        "robocopy",
    }
)
_SAFE_GIT_SUBCOMMANDS = frozenset(
    {
        "status",
        "diff",
        "log",
        "show",
        "rev-parse",
        "ls-files",
        "shortlog",
        "describe",
    }
)
_SENSITIVE_ENV_FRAGMENTS = (
    "API_KEY",
    "SECRET",
    "TOKEN",
    "PASSWORD",
    "PRIVATE_KEY",
    "OPENAI_",
    "ANTHROPIC_",
    "GEMINI_",
    "AWS_ACCESS_KEY",
)


@dataclass(frozen=True)
class CommandResult:
    argv: list[str]
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool
    cancelled: bool
    truncated: bool


def _normalize_exe(raw_exe: str) -> str:
    base = os.path.basename(raw_exe).lower()
    for ext in (".exe", ".cmd", ".bat", ".com", ".ps1"):
        if base.endswith(ext):
            base = base[: -len(ext)]
            break
    return base


def _strip_outer_quotes(token: str) -> str:
    if len(token) >= 2 and token[0] == token[-1] and token[0] in {'"', "'"}:
        return token[1:-1]
    return token


def _scrubbed_env() -> dict[str, str]:
    clean: dict[str, str] = {}
    for k, v in os.environ.items():
        upper = k.upper()
        if any(frag in upper for frag in _SENSITIVE_ENV_FRAGMENTS):
            continue
        clean[k] = v
    return clean


def parse_and_validate_command(command: str) -> list[str]:
    stripped = command.strip()
    if not stripped:
        raise AppError("VALIDATION_ERROR", "Command cannot be empty.", 422)

    for bad in _FORBIDDEN_SUBSTRINGS:
        if bad in stripped:
            raise AppError(
                "COMMAND_BLOCKED",
                f"Shell metacharacter '{bad.strip() or 'newline'}' is not allowed.",
                403,
            )

    try:
        raw_tokens = shlex.split(stripped, posix=False)
    except ValueError as exc:
        raise AppError("VALIDATION_ERROR", f"Invalid command quoting: {exc}", 422) from exc

    if not raw_tokens:
        raise AppError("VALIDATION_ERROR", "Command cannot be empty.", 422)

    argv = [_strip_outer_quotes(t) for t in raw_tokens]
    exe = _normalize_exe(argv[0])
    lower_args = [a.lower() for a in argv[1:]]

    if exe in _BLOCKED_EXES:
        raise AppError(
            "COMMAND_BLOCKED",
            f"Command '{exe}' is blocked by security policy.",
            403,
        )

    if exe == "rm" and any(
        a == "--recursive" or (a.startswith("-") and not a.startswith("--") and "r" in a[1:])
        for a in lower_args
    ):
        raise AppError("COMMAND_BLOCKED", "Recursive delete (rm -r) is blocked.", 403)

    if exe in {"del", "rmdir", "rd"} and any(a in {"/s", "/q"} for a in lower_args):
        raise AppError("COMMAND_BLOCKED", f"Recursive delete ({exe} /s) is blocked.", 403)

    if exe in {"remove-item", "ri"} and any(
        a in {"-r", "-rec", "-recurse", "-force"} for a in lower_args
    ):
        raise AppError("COMMAND_BLOCKED", "Recursive/force Remove-Item is blocked.", 403)

    if exe == "git":
        _validate_git_args(argv[1:])

    return argv


def _validate_git_args(args: list[str]) -> None:
    # Block config/repo override flags that allow command execution or workspace escape
    for raw in args:
        low = raw.lower()
        if (
            raw in {"-c", "-C"}
            or low.startswith("--git-dir")
            or low.startswith("--work-tree")
            or low.startswith("--exec-path")
            or low.startswith("--config-env")
            or low in {"--force", "-f", "--hard"}
            or raw == "-D"
        ):
            raise AppError(
                "COMMAND_BLOCKED",
                f"Git flag '{raw}' is blocked by security policy.",
                403,
            )

    subcmd = next((a.lower() for a in args if not a.startswith("-")), None)
    if subcmd not in _SAFE_GIT_SUBCOMMANDS:
        raise AppError(
            "COMMAND_BLOCKED",
            f"Git subcommand '{subcmd or ''}' is blocked in terminal. "
            "Use the Git Checkpoint panel for safe commits.",
            403,
        )


def _resolve_executable(exe: str, *, allow_abs_exe: bool = False) -> str:
    if os.path.isabs(exe):
        if allow_abs_exe and os.path.isfile(exe):
            return exe
        # Allow sys.executable explicitly for hermetic Python test calls
        if os.path.normcase(os.path.realpath(exe)) == os.path.normcase(
            os.path.realpath(sys.executable)
        ):
            return exe
        raise AppError(
            "COMMAND_BLOCKED",
            "Absolute executable paths are not allowed; use a command name on PATH.",
            403,
        )
    found = shutil.which(exe)
    if found:
        return found
    raise AppError("COMMAND_NOT_FOUND", f"Executable not found on PATH: {exe}", 422)


async def kill_process_tree(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    if sys.platform == "win32" and proc.pid:
        try:
            killer = await asyncio.create_subprocess_exec(
                "taskkill",
                "/F",
                "/T",
                "/PID",
                str(proc.pid),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(killer.wait(), timeout=5.0)
        except Exception:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
    else:
        try:
            proc.kill()
        except ProcessLookupError:
            pass


def _cap_and_redact(raw: bytes) -> tuple[str, bool]:
    truncated = len(raw) > MAX_OUTPUT_BYTES
    sliced = raw[:MAX_OUTPUT_BYTES] if truncated else raw
    text = redact_secrets(sliced.decode("utf-8", errors="replace"))
    if truncated:
        text += "\n[output truncated at 64 KB]"
    return text, truncated


async def execute_argv(
    *,
    root_path: str,
    argv: list[str],
    cwd_rel: str = "",
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
    cancel_event: asyncio.Event | None = None,
    on_spawned=None,
    allow_abs_exe: bool = False,
) -> CommandResult:
    _, cwd, _ = resolve_project_path(root_path, cwd_rel, for_write=False)
    if not os.path.isdir(cwd):
        raise AppError("NOT_FOUND", f"Working directory does not exist: {cwd_rel}", 404)

    resolved_exe = _resolve_executable(argv[0], allow_abs_exe=allow_abs_exe)
    exec_argv = [resolved_exe, *argv[1:]]
    bounded_timeout = max(1, min(timeout_sec, MAX_TIMEOUT_SEC))

    kwargs: dict[str, object] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

    start = time.monotonic()
    proc = await asyncio.create_subprocess_exec(
        *exec_argv,
        cwd=cwd,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=_scrubbed_env(),
        **kwargs,  # type: ignore[arg-type]
    )
    if on_spawned is not None:
        on_spawned(proc)

    timed_out = False
    cancelled = False

    comm_task = asyncio.create_task(proc.communicate())
    cancel_task = (
        asyncio.create_task(cancel_event.wait()) if cancel_event is not None else None
    )

    try:
        wait_set: set[asyncio.Task[object]] = {comm_task}
        if cancel_task is not None:
            wait_set.add(cancel_task)
        done, _ = await asyncio.wait(
            wait_set,
            timeout=float(bounded_timeout),
            return_when=asyncio.FIRST_COMPLETED,
        )
        if comm_task not in done:
            if cancel_task is not None and cancel_task in done:
                cancelled = True
            else:
                timed_out = True
            await kill_process_tree(proc)
            try:
                stdout_b, stderr_b = await asyncio.wait_for(comm_task, timeout=5.0)
            except TimeoutError:
                comm_task.cancel()
                await asyncio.gather(comm_task, return_exceptions=True)
                stdout_b, stderr_b = b"", b""
        else:
            stdout_b, stderr_b = await comm_task
    finally:
        if cancel_task is not None and not cancel_task.done():
            cancel_task.cancel()
            await asyncio.gather(cancel_task, return_exceptions=True)

    duration_ms = int((time.monotonic() - start) * 1000)
    stdout_text, trunc_out = _cap_and_redact(stdout_b)
    stderr_text, trunc_err = _cap_and_redact(stderr_b)

    return CommandResult(
        argv=argv,
        exit_code=proc.returncode,
        stdout=stdout_text,
        stderr=stderr_text,
        duration_ms=duration_ms,
        timed_out=timed_out,
        cancelled=cancelled,
        truncated=trunc_out or trunc_err,
    )
