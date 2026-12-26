"""Record declared licenses from the staged runtime and local dependency locks."""
import csv
import json
import subprocess
from pathlib import Path
from importlib.metadata import distributions
from collections import Counter

root = Path(__file__).resolve().parents[1]
desktop = root / "apps/desktop"
native = desktop / "src-tauri"
rows = set()


def record(source, name, version, license_id):
    value = (license_id or "").strip()
    if len(value) > 120 or "\n" in value or not value:
        value = "REVIEW"
    rows.add((source, name, version, value))


packages = native / "target/kiln-runtime/Lib/site-packages"
if not packages.is_dir():
    raise SystemExit("Stage runtime first")
for pkg in distributions(path=[str(packages)]):
    meta = pkg.metadata
    license_id = meta.get("License-Expression") or meta.get("License")
    if not license_id or "\n" in license_id.strip():
        labels = [s.split(" :: ")[-1] for s in meta.get_all("Classifier", []) if s.startswith("License :: OSI Approved :: ")]
        license_id = " / ".join(labels) or (license_id or "").split("\n")[0].strip()
        if license_id == "BSD License":
            for path in pkg.files or ():
                if path.name.startswith("LICENSE") and "endorse" in pkg.locate_file(path).read_text(encoding="utf8"):
                    license_id = "BSD-3-Clause"
    record("python", meta["Name"], pkg.version, license_id)
for key, item in json.loads((desktop / "package-lock.json").read_bytes())["packages"].items():
    if key and not item.get("dev"):
        record("npm", key.split("node_modules/")[-1], item["version"], item.get("license"))
tree = subprocess.check_output(
    ["cargo", "tree", "--locked", "--offline", "--target", "x86_64-pc-windows-msvc",
     "--edges", "normal,build", "--prefix", "none", "--format", "{p}|{l}"],
    cwd=native, text=True,
)
for line in tree.splitlines()[1:]:
    package, declared = line.removesuffix(" (*)").split("|", 1)
    name, version, *_ = package.split()
    record("cargo-windows", name, version.removeprefix("v"), declared)
with (root / "docs/dependency-licenses.csv").open("w", newline="", encoding="utf8") as fh:
    writer = csv.writer(fh, lineterminator="\n")
    writer.writerow(["scope", "package", "version", "declared_license"])
    writer.writerows(sorted(rows))
print(Counter(row[0] for row in rows))
print("Missing or long form licenses:", sum(row[-1] == "REVIEW" for row in rows))
