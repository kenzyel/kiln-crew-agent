"""Click each non-shell button in a seeded Edge session. Never confirm destructive prompts."""
import json
import os
import re
from pathlib import Path
from prism_expect import check
from collections import Counter
from playwright.sync_api import TimeoutError as PlaywrightTimeout


def sweep(page, browser, root, errors):
    out = root/"apps/desktop/src-tauri/target"/("prism-interactions-v6-"+os.getenv("KILN_RUN_ID",os.getenv("KILN_FIRST","0"))+".json")
    page.evaluate("localStorage.setItem('kiln.setup.v4','done')")
    page.reload()
    page.emulate_media(reduced_motion="reduce")
    page.evaluate("document.documentElement.dataset.motion='reduce'")
    page.set_default_timeout(2500)
    page.set_default_navigation_timeout(15000)
    results = []
    signals = []
    page.on("dialog",lambda d:(signals.append("prompt"),d.dismiss()))
    page.on("filechooser",lambda f:signals.append("filechooser"))
    page.on("download",lambda d:(signals.append("download"),d.cancel()))
    page.on("response",lambda r:signals.append(str(r.status)+" "+r.request.method+" "+r.url.split("?")[0].split("/api/v1/")[-1]) if "/api/v1/" in r.url else None)
    controls=page.locator("button:visible:not([data-action]):not(.motion):not(footer button)")
    def enter(i):
        page.evaluate("i=>location.hash='p'+i",i)
        page.locator(f"#prism[data-page='{i}'] section#p{i}").wait_for()

    def labels():
        return controls.evaluate_all("""bs=>bs.map(b=>[b.getAttribute('aria-label')||b.title||b.innerText,b.disabled])""")

    def state():
        return page.evaluate("""()=>[location.hash,document.documentElement.dataset.theme,document.body.innerText,document.querySelector('#prism').shadowRoot.textContent,Array.from(document.querySelectorAll('[aria-pressed=true]'),b=>b.innerText)]""")

    first=int(os.getenv("KILN_FIRST","0"))
    last=int(os.getenv("KILN_LAST","65"))
    for i in range(first,last):
        enter(i)
        page.wait_for_timeout(250)
        items=labels()
        counts=Counter()
        sequence=list(enumerate(items))
        if i==13:
            sequence.sort(key=lambda entry:entry[1][0]=="Arsipkan")
        if i==1:
            sequence.sort(key=lambda entry:"Aktif" in entry[1][0])
        for index,(label,disabled) in sequence:
            ordinal=counts[label]
            counts[label]+=1
            row=dict(page=i,index=index,label=label,status="disabled")
            results.append(row)
            if i==25 and label=="Jalankan alat":
                reference=(Path.home()/"Downloads/Kiln-Prism-Studio.html").read_text("utf8")
                assert re.search(r"<button[^>]*\bdisabled[^>]*>Jalankan alat</button>",reference)
                assert disabled and controls.nth(index).is_disabled()
                page.get_by_role("heading",name="Akses dibatasi").wait_for()
                row.update(status="pass",action="Contoh nonaktif sesuai HTML. Tidak dieksekusi.")
                continue
            if disabled:
                continue
            if i!=1 or page.url.split("#")[-1]!="p1":
                enter(57 if i!=57 else 52)
                enter(i)
            signals.clear()
            try:
                for attempt in range(12):
                    matches=[j for j,(name,_) in enumerate(labels()) if name==label or
                             label.startswith("Urutkan /") and name.startswith("Urutkan /")]
                    if len(matches)>ordinal:
                        break
                    page.wait_for_timeout(80)
                if len(matches)<=ordinal:
                    row["status"]="changed"
                    continue
                button=controls.nth(matches[ordinal])
                if i==0:
                    page.wait_for_timeout(230)
                    matches=[j for j,(name,_) in enumerate(labels()) if name==label]
                    button=controls.nth(matches[ordinal])
                if label.startswith("Urutkan /"):
                    row["label"]=label=button.inner_text()
                named=controls.and_(page.get_by_role("button",name=label,exact=True))
                if named.count()>ordinal:
                    button=named.nth(ordinal)
                if i==27 and label=="Buka":
                    row["project"]=button.locator("..").locator("b").inner_text()
                before=state()
                signals.clear()
                if i in [12,15,17,39,40,41,44,46]:
                    page.evaluate("""()=>{window.invalidCount=0;
                        const report=()=>window.invalidCount++;
                        document.addEventListener("invalid",report,true);
                        document.querySelector("#prism").shadowRoot.addEventListener("invalid",report,true)}""")
                endpoint=None
                if label=="Refresh": endpoint="workflows" if i==21 else "models"
                if label=="Segarkan": endpoint="system/backups" if i==35 else "approvals"
                if label=="Deteksi lokal": endpoint="models"
                mutation={
                    (9,"Test Connection"):"models/test-connection",(9,"Save Settings"):"settings",
                    (11,"Simpan mode"):"settings",(36,"Simpan"):"settings",(55,"Tetap lokal"):"settings",
                    (13,"Sematkan"):"conversations/",(13,"Arsipkan"):"conversations/",
                    (14,"Simpan grup"):"conversations/",(30,"Simpan"):"conversations/",(38,"Simpan"):"conversations/",
                    (45,"Simpan penugasan"):"conversations/",(35,"Buat cadangan"):"system/backups",
                    (31,"Duplicate"):"agents/",(31,"Reset to Default"):"agents/"
                }.get((i,label))
                if mutation:
                    with page.expect_response(lambda res: res.request.method in ("PATCH","POST")
                            and "/api/v1/"+mutation in res.url,timeout=15000) as received:
                        button.click(timeout=2500)
                    res=received.value
                    assert res.ok, res.status
                    obj=res.json()
                    if mutation in ("settings","conversations/"):
                        patch=res.request.post_data_json
                        fields=set(patch)-{"expected_updated_at"}
                        assert fields and all(k in obj and obj[k]==patch[k] for k in fields),fields
                        if i==55: assert obj["ai_mode"]=="local" and not obj["allow_cloud_fallback"]
                        if label=="Sematkan": assert obj["pinned"]
                        if label=="Arsipkan": assert obj["archived"]
                    elif mutation=="agents/":
                        assert obj["id"] and obj["display_name"]
                        if label=="Duplicate": assert not obj["is_builtin"]
                    else:
                        assert obj
                    row["loaded"]=mutation
                elif endpoint:
                    page.wait_for_timeout(350)
                    with page.expect_response(lambda res: res.request.method=="GET" and
                            res.url.split("?")[0].endswith("/api/v1/"+endpoint)) as received:
                        button.click(timeout=2500)
                    res=received.value
                    if res.ok and isinstance(res.json(),(dict,list)):
                        row["loaded"]=endpoint
                else:
                    button.click(timeout=2500)
                page.wait_for_timeout(95)
                after=state()
                row.update(status="clicked",changed=before!=after,target=after[0],events=list(signals))
                check(page,row,ordinal)
                if label in ("Uji kemampuan lokal","Benchmark 3 putaran"):
                    count=1 if label=="Uji kemampuan lokal" else 3
                    button.locator("..").get_by_text(f"dari {count} / median",exact=False).first.wait_for(timeout=150000)
                    assert sum(e=="200 POST models/check" for e in signals)==count
                    row.update(status="pass",action=f"{count} hasil pengukuran lokal",events=list(signals))
                if row.get("loaded"):
                    row.update(status="pass",action="Respons API "+row["loaded"])
                if i in [12,15,17,39,40,41,44,46] and page.evaluate("window.invalidCount>0"):
                    row.update(status="pass",action="Validasi formulir kosong")
                if i==1 and "Aktif" in label and after!=before:
                    if "Nonaktif" in button.inner_text():
                        button.click()
                        page.wait_for_timeout(150)
                        row["restored"]="Aktif" in button.inner_text()
            except (PlaywrightTimeout,AssertionError) as exc:
                row.update(status="failed" if row["status"]=="clicked" else "blocked",reason=str(exc)[:600])
            finally:
                page.keyboard.press("Escape")
                if page.get_by_role("dialog").count():
                    page.reload()
        out.write_text(json.dumps(dict(buttons=results,errors=errors),ensure_ascii=False,indent=1),encoding="utf8")
    print(Counter(r["status"] for r in results),len(errors))
    assert not errors
