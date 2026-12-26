"""Package the private Windows candidate after verifying the executable and QA data."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import json
import subprocess

root = Path(__file__).resolve().parents[3]
target = root / "apps/desktop/src-tauri/target"
gallery = target / "studio-019-retest"
installer = target / "release/bundle/nsis/Kiln Crew Agent_0.1.9_x64-setup.exe"
exe = target / "Kiln-Prism-Studio-0.1.9.exe"
seven = target / "tools-019/full/7z.exe"
report = json.loads((gallery / "audit.json").read_text(encoding="utf8"))
assert len(report)==65
assert all(b.get("click") in (None,"passed") for row in report for b in row["live"])
assert sum(b.get("click")=="passed" for row in report for b in row["live"])>=1835
assert "90 passed" in (target/"test019.log").read_text(encoding="utf16")
for name in ("actions2.log", "more4.log", "recheck019.log", "layout019.log"):
    assert "DELETE OK" in (target/name).read_text(encoding="utf16"), name
for src in (root/"backend/app",root/"backend/migrations"):
    for f in src.rglob("*.py"):
        built=target/"kiln-runtime"/f.relative_to(root/"backend")
        assert f.read_bytes()==built.read_bytes(),f
subprocess.run([seven,"t",installer],check=True,stdout=subprocess.DEVNULL)
def read_member(name):
    return subprocess.check_output([seven,"x","-so",installer,name])
assert read_member("kiln-crew-desktop.exe")==exe.read_bytes()
for name in ("conversations","integrations","models"):
    sub="kiln-runtime/app/api/v1/"+name+".py"
    assert read_member(sub)==(target/sub).read_bytes(),sub
signature=installer.with_suffix(".exe.sha256")
signature.write_text(sha256(installer.read_bytes()).hexdigest()+"  "+installer.name+"\n",encoding="ascii")
zip_path=target/"Kiln-0.1.9-private.zip"
with ZipFile(zip_path,"w") as archive:
    for f in [installer,signature,root/"docs/windows-0.1.9.md",root/"docs/dependency-licenses.csv"]:
        archive.write(f, f.name)
    for name in ("index.html","audit.json","verification.html"):
        archive.write(gallery/name,(gallery/name).relative_to(target))
    for i in range(65):
        for prefix in ("p","ref","diff"):
            f=gallery/f"{prefix}{i}.png"
            archive.write(f,f.relative_to(target))
    archive.write(target/"studio-019-actions/actions.json","studio-019-retest/actions.json")
    archive.write(target/"studio-019-layout/layout.json","evidence/layout.json")
    archive.write(gallery/"audit-before-recheck.json","evidence/audit-before-recheck.json")
    for name in ("actions2.log","more4.log","retest019.log","test019.log","layout019.log","recheck019.log"):
        log=(target/name).read_text(encoding="utf16")
        lines=[s for s in log.splitlines() if s.startswith(("PASS","LAYOUT","MOBILE","MATRIX","VISUAL","UNBOUND","MCP","INFERENCE","POLICY","THEMES","HUB","WORKFLOW","Routes","DELETE","90 passed"))]
        archive.writestr("evidence/"+name,"\n".join(lines))
with ZipFile(zip_path) as archive:
    assert len(archive.filelist)==211
    assert archive.testzip() is None
print("Package verified",zip_path.stat().st_size,signature.read_text())
