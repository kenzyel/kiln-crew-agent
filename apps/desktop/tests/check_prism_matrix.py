"""Compare the source prototype's section IDs with the verification matrix."""
import hashlib
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[3]
source = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "Downloads"
prototype = source / "Kiln-Prism-Studio.html"
context = source / "Kiln_Crew_Agent_Project_Context_v4.0.md"
assert context.read_bytes() == (root / "docs" / context.name).read_bytes()
html = prototype.read_text(encoding="utf8")
rows = (root / "docs/prism-verification.md").read_text(encoding="utf8")
sections = re.findall(r"<section id=p(\d+)>", html)
matrix = re.findall(r"^\| #p(\d+) \| [^|]+ \| [^|]+ \|$", rows, re.M)
assert list(map(str, range(65))) == sections == matrix, (sections, matrix)
print("65 matching source and matrix IDs. This checks inventory only.")
for file in (prototype, context):
    print(file.name, hashlib.sha256(file.read_bytes()).hexdigest())
