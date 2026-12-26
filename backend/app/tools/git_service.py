from dataclasses import dataclass

from app.core.errors import AppError
from app.tools.fs_service import resolve_project_path
from app.tools.terminal_service import execute_argv


@dataclass(frozen=True)
class GitChangedFile:
    status: str
    path: str


@dataclass(frozen=True)
class GitStatusResult:
    is_git_repo: bool
    branch: str | None
    is_clean: bool
    changed_files: list[GitChangedFile]


@dataclass(frozen=True)
class GitCheckpointResult:
    commit_hash: str
    message: str
    summary: str


async def _run_git(root_path: str, args: list[str], timeout_sec: int = 15):
    return await execute_argv(
        root_path=root_path,
        argv=["git", *args],
        timeout_sec=timeout_sec,
    )


async def get_git_status(root_path: str) -> GitStatusResult:
    check = await _run_git(root_path, ["rev-parse", "--is-inside-work-tree"])
    if check.exit_code != 0 or check.stdout.strip().lower() != "true":
        return GitStatusResult(is_git_repo=False, branch=None, is_clean=True, changed_files=[])

    branch_res = await _run_git(root_path, ["rev-parse", "--abbrev-ref", "HEAD"])
    branch = branch_res.stdout.strip() if branch_res.exit_code == 0 else None

    porcelain = await _run_git(root_path, ["status", "--porcelain=v1", "-z"])
    changed: list[GitChangedFile] = []
    tokens = porcelain.stdout.split("\x00")
    idx = 0
    while idx < len(tokens):
        entry = tokens[idx]
        idx += 1
        if len(entry) < 4 or entry.startswith("[output truncated"):
            continue
        code = entry[:2].strip() or "?"
        fpath = entry[3:]
        # Rename/copy entries are followed by an extra NUL-terminated original path
        if entry[0] in {"R", "C"} or entry[1] in {"R", "C"}:
            idx += 1
        changed.append(GitChangedFile(status=code, path=fpath))

    return GitStatusResult(
        is_git_repo=True,
        branch=branch,
        is_clean=len(changed) == 0,
        changed_files=changed,
    )


async def get_git_diff(root_path: str, relative_path: str | None = None) -> str:
    status = await get_git_status(root_path)
    if not status.is_git_repo:
        return ""
    args = ["diff", "HEAD"]
    if relative_path:
        _, _, rel_posix = resolve_project_path(root_path, relative_path, for_write=False)
        args.extend(["--", rel_posix])
    res = await _run_git(root_path, args)
    if res.exit_code != 0:
        # Unborn HEAD (no commits yet) -> diff working tree
        fallback_args = ["diff"]
        if relative_path:
            _, _, rel_posix = resolve_project_path(root_path, relative_path, for_write=False)
            fallback_args.extend(["--", rel_posix])
        res = await _run_git(root_path, fallback_args)
    return res.stdout


async def create_git_checkpoint(root_path: str, label: str) -> GitCheckpointResult:
    status = await get_git_status(root_path)
    if not status.is_git_repo:
        raise AppError("GIT_NOT_REPO", "Project directory is not a Git repository.", 422)
    if status.is_clean:
        raise AppError("NOTHING_TO_COMMIT", "Working tree is clean. Nothing to checkpoint.", 409)

    add_res = await _run_git(root_path, ["add", "-A"])
    if add_res.exit_code != 0:
        raise AppError(
            "GIT_ERROR",
            add_res.stderr.strip() or "Failed to stage files for checkpoint.",
            500,
        )

    clean_label = label.strip() or "workspace snapshot"
    commit_msg = f"kiln-checkpoint: {clean_label}"

    # Check if git identity is configured; provide safe fallback only if unset
    name_res = await _run_git(root_path, ["config", "user.name"])
    email_res = await _run_git(root_path, ["config", "user.email"])
    commit_args: list[str] = []
    if name_res.exit_code != 0 or not name_res.stdout.strip():
        commit_args.extend(["-c", "user.name=Kiln Crew"])
    if email_res.exit_code != 0 or not email_res.stdout.strip():
        commit_args.extend(["-c", "user.email=kiln@local"])
    commit_args.extend(["commit", "-m", commit_msg])

    commit_res = await _run_git(root_path, commit_args)
    if commit_res.exit_code != 0:
        raise AppError(
            "GIT_ERROR",
            commit_res.stderr.strip() or commit_res.stdout.strip() or "Git commit failed.",
            500,
        )

    sha_res = await _run_git(root_path, ["rev-parse", "--short", "HEAD"])
    commit_hash = sha_res.stdout.strip() if sha_res.exit_code == 0 else "unknown"
    return GitCheckpointResult(
        commit_hash=commit_hash,
        message=commit_msg,
        summary=commit_res.stdout.strip()[:400],
    )

async def push_target(root_path: str, destination: str) -> dict[str, str]:
    """Bind approval to exactly one commit and one configured destination."""
    import re
    from pathlib import Path
    from urllib.parse import urlsplit

    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}/[A-Za-z0-9_][A-Za-z0-9_./-]{0,190}", destination):
        raise AppError("INVALID_DESTINATION", "Gunakan format remote/cabang.", 422)
    remote, branch = destination.split("/", 1)
    ref = "refs/heads/" + branch
    if (await _run_git(root_path, ["check-ref-format", ref])).exit_code:
        raise AppError("INVALID_BRANCH", "Nama cabang tidak valid.", 422)
    urls = await _run_git(root_path, ["remote", "get-url", "--push", "--all", remote])
    commit = await _run_git(root_path, ["rev-parse", "--verify", "HEAD^{commit}"])
    if urls.exit_code or len(urls.stdout.splitlines()) != 1 or commit.exit_code:
        raise AppError("GIT_REMOTE", "Periksa remote dan buat commit terlebih dahulu.", 409)
    url = urls.stdout.strip()
    parts = urlsplit(url)
    local = Path(url)
    if local.is_absolute() and not local.drive.startswith(chr(92)) and local.is_dir():
        url = str(local.resolve())
        protocol = "file"
    elif (parts.scheme == "https" and parts.hostname and not parts.username and not parts.password
          and not parts.query and not parts.fragment and "@" not in parts.netloc):
        protocol = "https"
    else:
        raise AppError("GIT_URL", "Gunakan remote HTTPS tanpa kredensial atau repositori lokal absolut.", 422)
    return {"destination": destination, "url": url, "ref": ref, "commit": commit.stdout.strip(), "protocol": protocol}


async def push_approved(root_path: str, approved: dict) -> None:
    if await push_target(root_path, approved["destination"]) != approved:
        raise AppError("STALE_PUSH", "Commit atau tujuan berubah. Tinjau ulang.", 409)
    result = await _run_git(root_path, [
        "-c", "protocol.allow=never", "-c", "protocol." + approved["protocol"] + ".allow=always",
        "-c", "http.followRedirects=false", "-c", "credential.interactive=false",
        "push", "--no-verify", "--no-follow-tags", "--recurse-submodules=no",
        "--", approved["url"], approved["commit"] + ":" + approved["ref"],
    ], timeout_sec=60)
    if result.exit_code != 0 or result.timed_out:
        raise AppError("GIT_PUSH_FAILED", "Push gagal. Periksa akses dan riwayat cabang remote.", 409)

