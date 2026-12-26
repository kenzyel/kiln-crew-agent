"""Verify and archive only the private Windows QA build and its evidence."""
import json
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from studio_evidence import report

root = Path(__file__).resolve().parents[3]
target = root/"apps/desktop/src-tauri/target"
gallery = target/"studio-010-release"
seven = target/"tools-019/full/7z.exe"
installer = target/"release/bundle/nsis/Kiln Crew Agent_0.1.10_x64-setup.exe"
exe = target/"Kiln-Prism-Studio-0.1.10.exe"
log_files = {"test010latest":"95 passed", "vitest010":"22 passed", "cargotest010":"1 passed",
             "native010":"WebView2 65 routes", "upgrade010":"PASS restore on restart",
             "qa010-a6":"DELETE OK", "qa010-b2":"DELETE OK", "qa010-release":"DELETE OK"}
logs = {}
for name, marker in log_files.items():
    text = (target/f"{name}.log").read_text(encoding="utf16")
    assert marker in text, name
    logs[name]=[line for line in text.splitlines() if line.startswith((
        "PASS", "MATRIX", "MEMORY", "UNBOUND", "MOBILE", "LAYOUT", "ONBOARDING", "POLICY", "INFERENCE",
        "MCP", "THEMES", "WORKFLOW", "HUB", "VISUAL", "Routes", "DELETE", "WebView2",
        "test result:", "95 passed")) or "22 passed" in line]
layouts = target/"studio-010-b2/layout.json"
checks=json.loads(layouts.read_text())
assert len(checks)==195 and all(r["viewport"]<=1 and (r["overflow"] or 0)<=1 for r in checks)
report()
for sub in ("app","migrations"):
    for file in (root/"backend"/sub).rglob("*.py"):
        staged=target/"kiln-runtime"/file.relative_to(root/"backend")
        assert staged.read_bytes()==file.read_bytes(),file
items=[("kiln-crew-desktop.exe",exe)]+[("kiln-runtime/app/"+p,target/"kiln-runtime/app"/p)
                   for p in ["api/v1/studio.py","services/chat_service.py","orchestration/graph.py",
                             "schemas/conversation.py","api/v1/integrations.py","core/config.py"]]
with tempfile.TemporaryDirectory() as tmp:
    subprocess.run([seven,"x","-y",installer,*[p for p,_ in items],"-o"+tmp],check=True,stdout=subprocess.DEVNULL)
    for path,file in items:
        assert (Path(tmp)/path).read_bytes()==file.read_bytes(),path
digest=sha256(installer.read_bytes()).hexdigest()
sig=installer.with_suffix(".exe.sha256")
sig.write_text(digest+"  "+installer.name+"\n",encoding="ascii")
zip_path=target/"Kiln-0.1.10-private.zip"
with ZipFile(zip_path,"w") as archive:
    for file in [installer,sig,root/"docs/windows-0.1.10.md",root/"docs/dependency-licenses.csv"]:
        archive.write(file,file.name)
    for filename in ["index.html","audit.json","controls-149.json","verified.json","regions.json","verification.html"]:
        archive.write(gallery/filename,"studio-010-release/"+filename,compress_type=ZIP_DEFLATED)
    for i in range(65):
        for prefix in ["ref","p","diff"]:
            name=f"{prefix}{i}.png"
            archive.write(gallery/name,"studio-010-release/"+name)
    for suite in ["a6","b2","release"]:
        archive.write(target/f"studio-010-{suite}/input.jsonl",f"evidence/{suite}.jsonl",compress_type=ZIP_DEFLATED)
    archive.write(layouts,"evidence/layout.json",compress_type=ZIP_DEFLATED)
    archive.write(target/"studio-010-a6/actions.json","evidence/actions.json")
    for name,lines in logs.items():
        archive.writestr("evidence/"+name+".log","\n".join(lines))
with ZipFile(zip_path) as archive:
    assert archive.testzip() is None
    assert sha256(archive.read(installer.name)).hexdigest()==digest
print("Verified private package",zip_path.name,zip_path.stat().st_size,digest)

