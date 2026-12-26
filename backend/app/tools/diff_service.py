import difflib
import os
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import AppError
from app.tools.fs_service import (
    MAX_FILE_BYTES,
    compute_sha256_bytes,
    compute_sha256_text,
    resolve_project_path,
)


@dataclass(frozen=True)
class PatchPreview:
    relative_path: str
    change_type: str  # "create" | "modify" | "delete"
    before_sha256: str | None
    after_sha256: str | None
    diff_text: str


def make_unified_diff(
    relative_path: str,
    before_text: str,
    after_text: str,
    *,
    is_create: bool = False,
    is_delete: bool = False,
) -> str:
    fromfile = "/dev/null" if is_create else f"a/{relative_path}"
    tofile = "/dev/null" if is_delete else f"b/{relative_path}"
    before_lines = before_text.splitlines(keepends=True)
    after_lines = after_text.splitlines(keepends=True)
    diff = difflib.unified_diff(before_lines, after_lines, fromfile=fromfile, tofile=tofile)
    return "".join(diff)


def build_patch_preview(
    root_path: str,
    relative_path: str,
    *,
    change_type: str,
    new_content: str | None = None,
    expected_sha256: str | None = None,
) -> PatchPreview:
    _, target_real, rel_posix = resolve_project_path(root_path, relative_path, for_write=True)
    existed = os.path.isfile(target_real)
    before_text = ""
    before_sha: str | None = None

    if existed:
        if os.path.getsize(target_real) > MAX_FILE_BYTES:
            raise AppError(
                "FILE_TOO_LARGE",
                f"File exceeds {MAX_FILE_BYTES // 1024} KB patch limit: {rel_posix}",
                413,
            )
        raw = Path(target_real).read_bytes()
        if b"\x00" in raw:
            raise AppError(
                "UNSUPPORTED_MEDIA_TYPE",
                f"Cannot patch binary file: {rel_posix}",
                415,
            )
        before_sha = compute_sha256_bytes(raw)
        before_text = raw.decode("utf-8", errors="replace")
        if expected_sha256 is not None and before_sha != expected_sha256:
            raise AppError(
                "FILE_CONFLICT",
                f"File '{rel_posix}' changed on disk. Refresh before proposing patch.",
                409,
            )
    elif expected_sha256 is not None:
        raise AppError(
            "FILE_CONFLICT",
            f"File '{rel_posix}' no longer exists on disk.",
            409,
        )

    if change_type == "delete":
        if not existed:
            raise AppError("NOT_FOUND", f"File not found for delete: {rel_posix}", 404)
        diff_text = make_unified_diff(rel_posix, before_text, "", is_delete=True)
        return PatchPreview(
            relative_path=rel_posix,
            change_type="delete",
            before_sha256=before_sha,
            after_sha256=None,
            diff_text=diff_text,
        )

    if new_content is None:
        raise AppError("VALIDATION_ERROR", "new_content is required for create/modify patch.", 422)

    effective_type = "modify" if existed else "create"
    diff_text = make_unified_diff(
        rel_posix,
        before_text,
        new_content,
        is_create=not existed,
    )
    return PatchPreview(
        relative_path=rel_posix,
        change_type=effective_type,
        before_sha256=before_sha,
        after_sha256=compute_sha256_text(new_content),
        diff_text=diff_text,
    )
