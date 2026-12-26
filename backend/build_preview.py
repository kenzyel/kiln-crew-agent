"""Build the Windows x64 preview installer from a locked backend environment."""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
desktop = root / "apps/desktop"
native = desktop / "src-tauri"
target = native / "target"
setup = Path(os.environ["LOCALAPPDATA"]) / "tauri/NSIS-3.13/makensis.exe"
subprocess.run([sys.executable, "package_windows.py"], cwd=root / "backend", check=True)
subprocess.run(["npm.cmd", "run", "build"], cwd=desktop, check=True)
subprocess.run(
    ["cargo", "build", "--locked", "--release", "--features", "tauri/custom-protocol"],
    cwd=native, check=True,
)
runtime = target / "kiln-runtime"
archive = target / "Kiln-Preview.zip"
with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
    bundle.write(target / "release/kiln-crew-desktop.exe", "Kiln-Preview/kiln-crew-desktop.exe")
    for path in runtime.rglob("*"):
        if path.is_file():
            bundle.write(path, Path("Kiln-Preview") / path.relative_to(target))
subprocess.run([shutil.which("makensis") or str(setup), "preview.nsi"], cwd=native, check=True)
