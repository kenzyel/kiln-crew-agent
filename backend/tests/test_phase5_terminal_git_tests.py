import asyncio
import sys
from pathlib import Path

import pytest

from app.core.errors import AppError
from app.tools.git_service import create_git_checkpoint, get_git_diff, get_git_status
from app.tools.terminal_service import execute_argv, parse_and_validate_command
from app.tools.test_runner import detect_test_runners


def test_command_parser_blocks_metacharacters_and_denylist() -> None:
    blocked = [
        "echo hi && echo bye",
        "echo hi | findstr hi",
        "echo hi > out.txt",
        "echo %SECRET%",
        "echo hi\nwhoami",
        "rm -rf /",
        "rm -r -f .",
        "cmd.exe /c dir",
        "cmd /r dir",
        r"C:\Windows\System32\cmd.exe /c dir",
        "powershell -enc AAA",
        "powershell -Command ls",
        "bash -c ls",
        "git -c alias.x=status x",
        "git.exe -C . push --force",
        "git checkout .",
        "git reset --hard HEAD~1",
        "git clean -fd",
    ]
    for cmd in blocked:
        with pytest.raises(AppError) as exc:
            parse_and_validate_command(cmd)
        assert exc.value.status_code == 403
        assert exc.value.code == "COMMAND_BLOCKED"

    # Quoted args stripped cleanly
    argv = parse_and_validate_command('python -c "print(123)"')
    assert argv == ["python", "-c", "print(123)"]


@pytest.mark.asyncio
async def test_execute_argv_redacts_secrets_and_supports_cancel(tmp_path: Path) -> None:
    # Secret redaction
    res = await execute_argv(
        root_path=str(tmp_path),
        argv=[sys.executable, "-c", "print('Bearer secret_tok_999999 sk-test1234567890')"],
    )
    assert res.exit_code == 0
    assert "secret_tok_999999" not in res.stdout
    assert "sk-test1234567890" not in res.stdout
    assert "[REDACTED]" in res.stdout

    # Live cancellation
    cancel_ev = asyncio.Event()

    async def _cancel_soon() -> None:
        await asyncio.sleep(0.15)
        cancel_ev.set()

    asyncio.create_task(_cancel_soon())
    res_cancel = await execute_argv(
        root_path=str(tmp_path),
        argv=[sys.executable, "-c", "import time; time.sleep(10)"],
        timeout_sec=10,
        cancel_event=cancel_ev,
    )
    assert res_cancel.cancelled is True


@pytest.mark.asyncio
async def test_git_service_status_diff_and_checkpoint(tmp_path: Path) -> None:
    repo = tmp_path / "gitrepo"
    repo.mkdir()
    init_res = await execute_argv(root_path=str(repo), argv=["git", "init"])
    assert init_res.exit_code == 0

    status_clean = await get_git_status(str(repo))
    assert status_clean.is_git_repo is True
    assert status_clean.is_clean is True

    with pytest.raises(AppError) as exc_clean:
        await create_git_checkpoint(str(repo), "empty")
    assert exc_clean.value.status_code == 409

    (repo / "hello.txt").write_text("line1\n", encoding="utf-8")
    status_dirty = await get_git_status(str(repo))
    assert status_dirty.is_clean is False
    assert any(f.path == "hello.txt" for f in status_dirty.changed_files)

    cp = await create_git_checkpoint(str(repo), "initial")
    assert cp.commit_hash != "unknown"
    assert cp.message == "kiln-checkpoint: initial"

    (repo / "hello.txt").write_text("line1\nline2\n", encoding="utf-8")
    diff_text = await get_git_diff(str(repo), "hello.txt")
    assert "+line2" in diff_text


@pytest.mark.asyncio
async def test_runner_detects_pytest_and_reports_honest_pass_and_fail(tmp_path: Path) -> None:
    proj = tmp_path / "pyproj"
    proj.mkdir()
    (proj / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (proj / "test_ok.py").write_text("def test_pass():\n    assert 1 + 1 == 2\n", encoding="utf-8")

    runners = detect_test_runners(str(proj))
    assert len(runners) == 1
    assert runners[0].framework == "pytest"

    # Run passing test via sys.executable -m pytest for hermeticity
    pass_res = await execute_argv(
        root_path=str(proj),
        argv=[sys.executable, "-m", "pytest", "-q"],
    )
    assert pass_res.exit_code == 0

    (proj / "test_fail.py").write_text("def test_boom():\n    assert False\n", encoding="utf-8")
    fail_res = await execute_argv(
        root_path=str(proj),
        argv=[sys.executable, "-m", "pytest", "-q"],
    )
    assert fail_res.exit_code != 0
