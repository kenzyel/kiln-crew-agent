import json
import sys

import pytest

from app.orchestration import webapp as w


def test_design_from_agent_and_frozen_checks(tmp_path):
    goal = "Buat aplikasi web interaktif"
    assert w.requested(goal, {a for _, a, _ in w.STEPS})
    assert not w.requested("Buat aplikasi Android Kotlin", {a for _, a, _ in w.STEPS})
    design = {
        "design": "panel",
        "steps": [
            {"action": "klik", "id": "aksi", "value": ""},
            {"action": "cek", "id": "hasil", "value": "ya"},
        ],
    }
    assert w.schema("design", goal)
    w.verify(tmp_path, "design", json.dumps(design), goal)
    assert (tmp_path / "tests.txt").read_text() == "klik #aksi; cek #hasil=ya"
    assert 'button id="aksi"' in w.prompt("prototype", goal, tmp_path)


def test_untrusted_instructions_cannot_become_test_code():
    for t in ["cek #a=1", "klik #go; jalankan foo", "klik #go; cek #a .b=yes"]:
        with pytest.raises(ValueError):
            w.parse_steps(t)
    with pytest.raises(ValueError):
        w.source("<html><script>fetch('/api')</script></html>")
    assert 'sandbox="allow-scripts"' in w.isolated("<p>OK</p>")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Edge")
def test_browser_requires_actual_state_change(tmp_path):
    goal = "Buat aplikasi web. Uji: klik #aksi; cek #hasil=1"
    w.verify(tmp_path, "design", "UI", goal)
    raw = """<html><body><button id="aksi">OK</button><span id="hasil">0</span>
    <script>document.querySelector('button').onclick=()=>document.querySelector('span').textContent='2'</script>
    </body></html>"""
    _, data = w.verify(tmp_path, "prototype", raw, goal)
    assert not all(v is True for v in data["cases"].values())
    with pytest.raises(ValueError):
        w.verify(tmp_path, "revision", raw, goal)
    assert not (tmp_path / "index.html").exists()
    _, data = w.verify(tmp_path, "revision", raw.replace("'2'", "'1'"), goal)
    assert all(v is True for v in data["cases"].values())
    assert (tmp_path / "index.html").is_file()
