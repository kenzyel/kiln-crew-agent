import hashlib
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from app.core.errors import AppError

MAX_FILE_BYTES = 512 * 1024  # 512 KB
IGNORED_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "target",
        "dist",
        ".next",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
    }
)
WINDOWS_RESERVED_NAMES = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
)


@dataclass(frozen=True)
class TreeNode:
    name: str
    relative_path: str
    kind: str  # "dir" | "file"
    size_bytes: int | None = None
    children: list["TreeNode"] | None = None


@dataclass(frozen=True)
class FileContentResult:
    relative_path: str
    content: str
    sha256: str
    size_bytes: int
    modified_at: str


@dataclass(frozen=True)
class SearchMatch:
    relative_path: str
    line_number: int
    line_text: str


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_sha256_text(text: str) -> str:
    return compute_sha256_bytes(text.encode("utf-8"))


def _validate_root(root_path: str) -> str:
    if not root_path or not root_path.strip():
        raise AppError("PROJECT_ROOT_INVALID", "Project root path is empty.", 422)
    root_real = os.path.realpath(root_path)
    if not os.path.isdir(root_real):
        raise AppError(
            "PROJECT_ROOT_INVALID",
            f"Project root directory does not exist: {root_path}",
            422,
        )
    return root_real


def _normalize_rel_posix(root_real: str, target_real: str) -> str:
    rel = os.path.relpath(target_real, root_real)
    if rel == ".":
        return ""
    return rel.replace("\\", "/")


def resolve_project_path(
    root_path: str,
    relative_path: str,
    *,
    for_write: bool = False,
) -> tuple[str, str, str]:
    """Resolve and validate a relative path strictly inside root_path.

    Returns (root_real, target_real, normalized_posix_rel).
    """
    root_real = _validate_root(root_path)
    raw = relative_path.strip()

    if raw in {"", "."}:
        if for_write:
            raise AppError(
                "PATH_OUTSIDE_WORKSPACE",
                "Cannot write directly to project root directory.",
                403,
            )
        return root_real, root_real, ""

    if "\x00" in raw:
        raise AppError("PATH_OUTSIDE_WORKSPACE", "Invalid NUL byte in path.", 403)

    if (
        os.path.isabs(raw)
        or raw.startswith("/")
        or raw.startswith("\\")
        or os.path.splitdrive(raw)[0] != ""
        or ":" in raw
    ):
        raise AppError(
            "PATH_OUTSIDE_WORKSPACE",
            f"Path must be relative to the project root: {relative_path}",
            403,
        )

    parts = [p for p in re.split(r"[\\/]+", raw) if p]
    if any(p == ".." for p in parts):
        raise AppError(
            "PATH_OUTSIDE_WORKSPACE",
            f"Path traversal is not allowed: {relative_path}",
            403,
        )

    if for_write:
        for seg in parts:
            norm = seg.rstrip(". ").lower()
            if norm == ".git":
                raise AppError(
                    "PATH_OUTSIDE_WORKSPACE",
                    "Direct writes inside .git are forbidden.",
                    403,
                )
            stem = norm.split(".", 1)[0].rstrip(" ")
            if stem in WINDOWS_RESERVED_NAMES:
                raise AppError(
                    "PATH_OUTSIDE_WORKSPACE",
                    f"Windows reserved device name not allowed: {seg}",
                    403,
                )

    joined = os.path.join(root_real, *parts)
    root_norm = os.path.normcase(root_real)

    # Check symlink escape before and after realpath (catches dangling symlinks too)
    if for_write and os.path.islink(joined):
        link_real = os.path.normcase(os.path.realpath(joined))
        try:
            if os.path.commonpath([root_norm, link_real]) != root_norm:
                raise AppError(
                    "PATH_OUTSIDE_WORKSPACE",
                    f"Symlink escapes project root: {relative_path}",
                    403,
                )
        except ValueError as exc:
            raise AppError(
                "PATH_OUTSIDE_WORKSPACE",
                f"Symlink escapes project root across drives: {relative_path}",
                403,
            ) from exc

    target_real = os.path.realpath(joined)
    target_norm = os.path.normcase(target_real)
    try:
        common = os.path.commonpath([root_norm, target_norm])
    except ValueError as exc:
        raise AppError(
            "PATH_OUTSIDE_WORKSPACE",
            f"Path resolves outside project root: {relative_path}",
            403,
        ) from exc

    if common != root_norm:
        raise AppError(
            "PATH_OUTSIDE_WORKSPACE",
            f"Path resolves outside project root: {relative_path}",
            403,
        )

    if for_write:
        parent_real = os.path.normcase(os.path.realpath(os.path.dirname(target_real)))
        try:
            if os.path.commonpath([root_norm, parent_real]) != root_norm:
                raise AppError(
                    "PATH_OUTSIDE_WORKSPACE",
                    f"Parent directory resolves outside project root: {relative_path}",
                    403,
                )
        except ValueError as exc:
            raise AppError(
                "PATH_OUTSIDE_WORKSPACE",
                f"Parent directory resolves outside project root: {relative_path}",
                403,
            ) from exc

    rel_posix = _normalize_rel_posix(root_real, target_real)
    if for_write and any(seg.rstrip(". ").lower() == ".git" for seg in rel_posix.split("/")):
        raise AppError("PATH_OUTSIDE_WORKSPACE", "Direct writes inside .git are forbidden.", 403)

    return root_real, target_real, rel_posix


def list_tree(
    root_path: str,
    relative_path: str = "",
    *,
    max_depth: int = 4,
    max_entries: int = 500,
) -> list[TreeNode]:
    root_real, start_dir, _ = resolve_project_path(root_path, relative_path, for_write=False)
    if not os.path.isdir(start_dir):
        raise AppError("NOT_FOUND", f"Directory not found: {relative_path}", 404)

    root_norm = os.path.normcase(root_real)
    count = 0

    def _walk(current_dir: str, depth: int) -> list[TreeNode]:
        nonlocal count
        nodes: list[TreeNode] = []
        try:
            entries = sorted(
                os.scandir(current_dir),
                key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()),
            )
        except OSError:
            return nodes

        for entry in entries:
            if count >= max_entries:
                break
            if entry.name.lower() in IGNORED_DIRS:
                continue
            entry_real = os.path.realpath(entry.path)
            try:
                if os.path.commonpath([root_norm, os.path.normcase(entry_real)]) != root_norm:
                    continue
            except ValueError:
                continue

            rel_posix = _normalize_rel_posix(root_real, entry_real)
            count += 1
            if entry.is_dir(follow_symlinks=False):
                children = _walk(entry.path, depth + 1) if depth < max_depth else []
                nodes.append(
                    TreeNode(
                        name=entry.name,
                        relative_path=rel_posix,
                        kind="dir",
                        children=children,
                    )
                )
            else:
                try:
                    size = entry.stat(follow_symlinks=False).st_size
                except OSError:
                    size = None
                nodes.append(
                    TreeNode(
                        name=entry.name,
                        relative_path=rel_posix,
                        kind="file",
                        size_bytes=size,
                    )
                )
        return nodes

    return _walk(start_dir, 1)


def read_text_file(root_path: str, relative_path: str) -> FileContentResult:
    _, target_real, rel_posix = resolve_project_path(root_path, relative_path, for_write=False)
    if not os.path.isfile(target_real):
        raise AppError("NOT_FOUND", f"File not found: {relative_path}", 404)

    stat = os.stat(target_real)
    if stat.st_size > MAX_FILE_BYTES:
        raise AppError(
            "FILE_TOO_LARGE",
            f"File exceeds {MAX_FILE_BYTES // 1024} KB editor limit ({stat.st_size} bytes).",
            413,
        )

    data = Path(target_real).read_bytes()
    if b"\x00" in data:
        raise AppError(
            "UNSUPPORTED_MEDIA_TYPE",
            f"Binary file cannot be opened in text editor: {rel_posix}",
            415,
        )

    content = data.decode("utf-8", errors="replace")
    modified_iso = datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat()
    return FileContentResult(
        relative_path=rel_posix,
        content=content,
        sha256=compute_sha256_bytes(data),
        size_bytes=len(data),
        modified_at=modified_iso,
    )


def search_files(
    root_path: str,
    query: str,
    *,
    is_regex: bool = False,
    limit: int = 100,
) -> list[SearchMatch]:
    root_real = _validate_root(root_path)
    if not query.strip():
        return []
    try:
        pattern = re.compile(query if is_regex else re.escape(query), re.IGNORECASE)
    except re.error as exc:
        raise AppError("VALIDATION_ERROR", f"Invalid search regex: {exc}", 422) from exc

    matches: list[SearchMatch] = []
    root_norm = os.path.normcase(root_real)

    for dirpath, dirnames, filenames in os.walk(root_real):
        dirnames[:] = sorted(d for d in dirnames if d.lower() not in IGNORED_DIRS)
        for fname in sorted(filenames):
            if len(matches) >= limit:
                return matches
            full_path = os.path.join(dirpath, fname)
            real_path = os.path.realpath(full_path)
            try:
                if os.path.commonpath([root_norm, os.path.normcase(real_path)]) != root_norm:
                    continue
                if os.path.getsize(real_path) > MAX_FILE_BYTES:
                    continue
                raw = Path(real_path).read_bytes()
            except OSError:
                continue
            if b"\x00" in raw:
                continue
            rel_posix = _normalize_rel_posix(root_real, real_path)
            text = raw.decode("utf-8", errors="replace")
            for idx, line in enumerate(text.splitlines(), start=1):
                if pattern.search(line):
                    matches.append(
                        SearchMatch(
                            relative_path=rel_posix,
                            line_number=idx,
                            line_text=line[:300],
                        )
                    )
                    if len(matches) >= limit:
                        return matches
    return matches


def atomic_write_text_file(
    root_path: str,
    relative_path: str,
    content: str,
    *,
    expected_sha256: str | None = None,
) -> tuple[str, str | None, str, int, str]:
    """Atomically write UTF-8 text inside project root.

    Returns (rel_posix, before_sha256, after_sha256, bytes_written, change_type).
    """
    _, target_real, rel_posix = resolve_project_path(root_path, relative_path, for_write=True)
    if os.path.isdir(target_real):
        raise AppError("VALIDATION_ERROR", f"Target path is a directory: {rel_posix}", 422)
    encoded = content.encode("utf-8")
    if len(encoded) > MAX_FILE_BYTES:
        raise AppError(
            "FILE_TOO_LARGE",
            f"Content exceeds {MAX_FILE_BYTES // 1024} KB limit ({len(encoded)} bytes).",
            413,
        )
    existed = os.path.isfile(target_real)
    before_sha: str | None = None

    if existed:
        current_bytes = Path(target_real).read_bytes()
        before_sha = compute_sha256_bytes(current_bytes)
        if expected_sha256 is not None and before_sha != expected_sha256:
            raise AppError(
                "FILE_CONFLICT",
                f"File '{rel_posix}' changed on disk since it was loaded. Refresh before saving.",
                409,
            )
    else:
        if expected_sha256 is not None:
            raise AppError(
                "FILE_CONFLICT",
                f"File '{rel_posix}' no longer exists on disk.",
                409,
            )

    parent = os.path.dirname(target_real)
    os.makedirs(parent, exist_ok=True)
    after_sha = compute_sha256_bytes(encoded)

    fd, tmp_name = tempfile.mkstemp(prefix=".kiln_tmp_", dir=parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
        os.replace(tmp_name, target_real)
    except Exception:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        raise

    change_type = "modify" if existed else "create"
    return rel_posix, before_sha, after_sha, len(encoded), change_type


def delete_project_file(
    root_path: str,
    relative_path: str,
    *,
    expected_sha256: str | None = None,
) -> tuple[str, str | None]:
    _, target_real, rel_posix = resolve_project_path(root_path, relative_path, for_write=True)
    if not os.path.isfile(target_real):
        raise AppError("NOT_FOUND", f"File not found: {relative_path}", 404)
    current_bytes = Path(target_real).read_bytes()
    before_sha = compute_sha256_bytes(current_bytes)
    if expected_sha256 is not None and before_sha != expected_sha256:
        raise AppError(
            "FILE_CONFLICT",
            f"File '{rel_posix}' changed on disk since delete was proposed.",
            409,
        )
    os.unlink(target_real)
    return rel_posix, before_sha
