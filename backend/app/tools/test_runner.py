import json
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from app.tools.fs_service import _validate_root


@dataclass(frozen=True)
class DetectedTestRunner:
    id: str
    framework: str
    label: str
    command: str
    argv: list[str]
    cwd_rel: str


def _find_pytest_argv(root_real: str, subdir_rel: str) -> list[str]:
    base = Path(root_real) / subdir_rel if subdir_rel else Path(root_real)
    win_venv = base / ".venv" / "Scripts" / "pytest.exe"
    if win_venv.is_file():
        return [str(win_venv), "-q"]
    nix_venv = base / ".venv" / "bin" / "pytest"
    if nix_venv.is_file():
        return [str(nix_venv), "-q"]
    if shutil.which("pytest"):
        return ["pytest", "-q"]
    return [sys.executable, "-m", "pytest", "-q"]


def _has_pytest_config(directory: Path) -> bool:
    if (directory / "pytest.ini").is_file():
        return True
    pyproj = directory / "pyproject.toml"
    if pyproj.is_file():
        try:
            text = pyproj.read_text(encoding="utf-8", errors="ignore")
            if "pytest" in text.lower():
                return True
        except OSError:
            pass
    return False


def _has_npm_test_script(directory: Path) -> bool:
    pkg = directory / "package.json"
    if not pkg.is_file():
        return False
    try:
        data = json.loads(pkg.read_text(encoding="utf-8", errors="ignore"))
        scripts = data.get("scripts")
        return isinstance(scripts, dict) and bool(scripts.get("test"))
    except (OSError, json.JSONDecodeError):
        return False


def detect_test_runners(root_path: str) -> list[DetectedTestRunner]:
    root_real = _validate_root(root_path)
    root = Path(root_real)
    runners: list[DetectedTestRunner] = []

    # 1. Python / pytest (root or backend/)
    for sub in ("", "backend"):
        target = root / sub if sub else root
        if target.is_dir() and _has_pytest_config(target):
            argv = _find_pytest_argv(root_real, sub)
            label = f"pytest ({sub or 'root'})"
            runners.append(
                DetectedTestRunner(
                    id=f"pytest:{sub or 'root'}",
                    framework="pytest",
                    label=label,
                    command=" ".join(argv),
                    argv=argv,
                    cwd_rel=sub,
                )
            )

    # 2. Node / Vitest / npm test (root or apps/desktop/)
    for sub in ("", "apps/desktop"):
        target = root / sub if sub else root
        if target.is_dir() and _has_npm_test_script(target):
            argv = ["npm", "test"]
            label = f"npm test ({sub or 'root'})"
            runners.append(
                DetectedTestRunner(
                    id=f"npm:{sub or 'root'}",
                    framework="npm",
                    label=label,
                    command="npm test",
                    argv=argv,
                    cwd_rel=sub,
                )
            )

    # 3. Rust / cargo test (root or apps/desktop/src-tauri/)
    for sub in ("", "apps/desktop/src-tauri"):
        target = root / sub if sub else root
        if target.is_dir() and (target / "Cargo.toml").is_file():
            argv = ["cargo", "test", "--quiet"]
            label = f"cargo test ({sub or 'root'})"
            runners.append(
                DetectedTestRunner(
                    id=f"cargo:{sub or 'root'}",
                    framework="cargo",
                    label=label,
                    command="cargo test --quiet",
                    argv=argv,
                    cwd_rel=sub,
                )
            )

    # Deduplicate by id preserving order
    seen: set[str] = set()
    unique: list[DetectedTestRunner] = []
    for r in runners:
        if r.id not in seen:
            seen.add(r.id)
            unique.append(r)
    return unique


def find_runner_by_id(root_path: str, runner_id: str) -> DetectedTestRunner | None:
    for runner in detect_test_runners(root_path):
        if runner.id == runner_id:
            return runner
    return None


def is_path_valid_dir(path: str) -> bool:
    return bool(path) and os.path.isdir(path)
