"""Stage the locked Windows runtime for the NSIS build."""
import shutil
import sys
from pathlib import Path

backend = Path(__file__).resolve().parent
target = backend.parent / "apps/desktop/src-tauri/target/kiln-runtime"
base = Path(sys.base_prefix)
if sys.platform != "win32" or sys.version_info[:2] != (3, 12) or sys.prefix == sys.base_prefix:
    raise SystemExit("Use the backend Python 3.12 virtual environment")
if target.exists():
    if target.is_symlink() or target.is_junction():
        raise SystemExit("Unexpected staging path")
    shutil.rmtree(target)
target.mkdir(parents=True)
for pattern in ("python.exe", "*.dll", "LICENSE.txt"):
    for source in base.glob(pattern):
        shutil.copy2(source, target)
ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "site-packages")
for folder in ("DLLs", "Lib"):
    shutil.copytree(base / folder, target / folder, ignore=ignore)
shutil.copytree(Path(sys.prefix) / "Lib/site-packages", target / "Lib/site-packages",
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "ruff", "pytest"))
for folder in ("app", "migrations"):
    shutil.copytree(backend / folder, target / folder, ignore=ignore)
shutil.copy2(backend / "alembic.ini", target)
