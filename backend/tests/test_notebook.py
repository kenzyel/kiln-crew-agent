import sys

import pytest

from app.orchestration import notebook as n

ADD = "items.concat(text)"
REMOVE = "items.filter((item,i)=>i!==index)"
FIX = "items.includes(text)?items:items.concat(text)"


def test_extract_operations_without_other_script():
    raw = f"JS:\n{ADD}; extra();\n{REMOVE};\nother()"
    assert n.expressions(raw, 2) == [ADD, REMOVE]
    assert "extra()" not in n.render("#ffee00", ADD + ";extra()", REMOVE)
    assert n.expressions("return " + FIX + ";", 1) == [FIX]
    with pytest.raises(ValueError):
        n.expressions("extra()", 1)
    with pytest.raises(ValueError):
        n.render("</style>", ADD, REMOVE)


def test_report_rejects_modified_file(tmp_path):
    (tmp_path / "prototype.json").write_text("{}")
    (tmp_path / "revision.json").write_text('{"sha256":"invalid"}')
    (tmp_path / "index.html").write_text("changed")
    with pytest.raises(ValueError, match="berubah"):
        n.report(tmp_path, [])


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop browser")
def test_edge_revision(tmp_path):
    n.verify(tmp_path, "palette", "#ffffff")
    _, first = n.verify(tmp_path, "prototype", ADD + "\n" + REMOVE)
    assert not first["cases"]["Tolak duplikat"]
    assert not (tmp_path / "index.html").exists()
    _, final = n.verify(tmp_path, "revision", FIX)
    assert len(final["cases"]) == 7 and all(final["cases"].values())
    assert "7/7" in n.report(tmp_path, [])
