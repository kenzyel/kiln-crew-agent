"""Refresh the model variant row after catalog navigation changes selected repository."""
import json
from studio_matrix import exercise


def recheck(page,nav,output):
    path=output/"audit.json"
    rows=json.loads(path.read_text(encoding="utf8"))
    old=rows[41]
    page.emulate_media(reduced_motion="reduce")
    page.reload()
    page.locator("section[data-ready=true]").wait_for()
    nav(41)
    # Inspecting another catalog entry clears the selection. Select the actual
    # original variant via the UI again before comparing the complete inventory.
    selected=next((b for b in old["live"] if "Dipilih" in b["label"]),None)
    if selected:
        source=page.locator("#p41 button").nth(selected["j"])
        if "Dipilih" not in source.inner_text():
            with page.expect_response(lambda r:"/models/artifact?" in r.url,timeout=30000) as restore:
                source.click()
            assert restore.value.ok
            page.wait_for_function("j=>document.querySelectorAll('#p41 button')[j].innerText.includes('Dipilih')",arg=selected["j"])
    current=page.locator("#p41 button").evaluate_all("""els=>els.map(b=>b.innerText.trim().slice(0,80)||b.getAttribute('aria-label')||b.title)""")
    assert current==[b["label"] for b in old["live"]],(current,[b["label"] for b in old["live"]])
    (output/"audit-before-recheck.json").write_text(json.dumps(rows,ensure_ascii=False,indent=1),encoding="utf8")
    for b in old["live"]:
        b.pop("click",None)
    exercise(page,[old],output/"recheck.json")
    nav(41)
    for j in range(page.locator("#p41 .qopt").count()):
        b=page.locator("#p41 .qopt").nth(j)
        name=page.locator("#p41 .line b").nth(j).inner_text()
        with page.expect_response(lambda r:"/models/artifact?" in r.url,timeout=30000) as result:
            b.click()
        assert result.value.ok
        page.wait_for_function("name=>document.querySelector('#variant').textContent.startsWith(name)",arg=name,timeout=22000)
        assert "Dipilih" in b.inner_text()
        old["live"][25+j]["click"]="passed"
    def cancel(dialog):
        assert "Unduh" in dialog.message
        dialog.dismiss()
    page.once("dialog",cancel)
    with page.expect_event("dialog") as event:
        page.locator("#p41 .cta").click()
    assert event.value.type=="confirm"
    old["live"][-1]["click"]="passed"
    assert all(b.get("click")=="passed" for b in old["live"])
    old["retested"]="Same initial Qwen catalog selection. Download cancelled at confirmation."
    assert all(b.get("click") in (None,"passed") for row in rows for b in row["live"])
    path.write_text(json.dumps(rows,ensure_ascii=False,indent=1),encoding="utf8")
    print("PASS page 41 variants with selection restored",flush=True)
