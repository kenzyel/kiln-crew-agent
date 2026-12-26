import os
from pathlib import Path

import pytest

from app.core.errors import AppError
from app.tools.diff_service import build_patch_preview
from app.tools.fs_service import (
    atomic_write_text_file,
    delete_project_file,
    list_tree,
    read_text_file,
    resolve_project_path,
    search_files,
)


def test_path_sandbox_blocks_traversal_absolute_drive_ads_and_git(tmp_path: Path) -> None:
    proj = tmp_path / "repo"
    proj.mkdir()
    (proj / ".git").mkdir()
    (proj / ".git" / "config").write_text("cfg", encoding="utf-8")

    bad_paths = [
        "../outside.txt",
        "sub/../../outside.txt",
        str(tmp_path / "outside.txt"),
        "C:relative.txt",
        r"\\server\share\file.txt",
        "foo.txt:stream",
        "bad\x00name.txt",
    ]
    for bad in bad_paths:
        with pytest.raises(AppError) as exc:
            resolve_project_path(str(proj), bad, for_write=True)
        assert exc.value.status_code == 403
        assert exc.value.code == "PATH_OUTSIDE_WORKSPACE"

    # Writes inside .git (including NTFS trailing-dot/space variants) and reserved names are blocked
    for bad_write in (".git/config", ".git./config", ".git /config", "con .txt", "nul .txt"):
        with pytest.raises(AppError) as exc_git:
            resolve_project_path(str(proj), bad_write, for_write=True)
        assert exc_git.value.status_code == 403


def test_tree_read_search_atomic_write_conflict_and_diff(tmp_path: Path) -> None:
    proj = tmp_path / "app"
    proj.mkdir()
    (proj / "node_modules").mkdir()
    (proj / "node_modules" / "ignored.js").write_text("needle", encoding="utf-8")
    (proj / "src").mkdir()
    (proj / "src" / "main.py").write_text("print('hello needle')\n", encoding="utf-8")
    (proj / "bin.dat").write_bytes(b"\x00\x01\x02")

    tree = list_tree(str(proj))
    names = [n.name for n in tree]
    assert "node_modules" not in names
    assert "src" in names

    # Binary file rejected
    with pytest.raises(AppError) as exc_bin:
        read_text_file(str(proj), "bin.dat")
    assert exc_bin.value.status_code == 415

    # Read and search
    res = read_text_file(str(proj), "src/main.py")
    assert "hello needle" in res.content
    matches = search_files(str(proj), "needle")
    assert len(matches) == 1
    assert matches[0].relative_path == "src/main.py"
    assert matches[0].line_number == 1

    # Patch preview generates unified diff without touching disk
    preview = build_patch_preview(
        str(proj),
        "src/main.py",
        change_type="modify",
        new_content="print('updated')\n",
        expected_sha256=res.sha256,
    )
    assert "-print('hello needle')" in preview.diff_text
    assert "+print('updated')" in preview.diff_text
    assert "hello needle" in (proj / "src" / "main.py").read_text(encoding="utf-8")

    # Optimistic concurrency conflict
    with pytest.raises(AppError) as exc_conf:
        atomic_write_text_file(
            str(proj),
            "src/main.py",
            "overwrite\n",
            expected_sha256="deadbeef",
        )
    assert exc_conf.value.status_code == 409

    # Valid atomic write succeeds
    rel, before_sha, after_sha, nbytes, change_type = atomic_write_text_file(
        str(proj),
        "src/main.py",
        "print('updated')\n",
        expected_sha256=res.sha256,
    )
    assert rel == "src/main.py"
    assert before_sha == res.sha256
    assert after_sha != before_sha
    assert change_type == "modify"
    assert nbytes > 0

    # Delete succeeds with matching sha
    del_rel, _ = delete_project_file(str(proj), "src/main.py", expected_sha256=after_sha)
    assert del_rel == "src/main.py"
    assert not os.path.exists(proj / "src" / "main.py")
