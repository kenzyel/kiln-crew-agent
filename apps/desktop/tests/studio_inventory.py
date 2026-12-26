"""Compare button labels without assuming label matches are functional tests."""
from collections import Counter
from html import escape
from pathlib import Path


def compare(page,browser,root,errors):
    ref=browser.new_page(viewport={"width":1440,"height":900})
    ref.route("https://**",lambda r:r.abort())
    ref.goto((Path.home()/"Downloads/Kiln-Prism-Studio.html").as_uri())
    page.evaluate("localStorage.setItem('kiln.setup.v4','done')")
    page.reload()
    output=["""<!doctype html><meta charset=utf-8><title>Kontrol Kiln 0.1.7</title>
<style>body{background:#0a0c1b;color:white;font:15px/1.6 system-ui;margin:4%}details{padding:14px;border-bottom:1px solid #383c55}summary{cursor:pointer}b{color:#b9abff}a{color:#88e6df}</style>
<h1>Inventaris kontrol 0.1.7</h1>
<p>Perbandingan nama tombol pada kondisi awal pengujian. Setiap nama ditampilkan sekali per halaman. Perbedaan menyertakan bahasa, data dinamis dan keadaan halaman. Nama yang sama belum membuktikan fungsi yang sama.</p>"""]
    for i in range(65):
        for tab in [ref,page]:
            tab.evaluate("i=>location.hash='p'+i",i)
        page.locator(f"#prism[data-page='{i}'] section#p{i}").wait_for()
        page.wait_for_timeout(230)
        def buttons(tab):
            return set(tab.locator("button:visible").evaluate_all("""bs=>bs.map(b=>(b.getAttribute('aria-label')||b.title||b.innerText).trim().replace(/\\s+/g,' '))"""))
        ref_names=buttons(ref)
        live_names=buttons(page)
        output.append(f'<details><summary>#{i} · {len(ref_names)} HTML / {len(live_names)} aplikasi</summary><a href="prism-report-017/index.html#p{i}">Lihat perbandingan</a>')
        for title,names in [("Hanya HTML",ref_names-live_names),("Hanya aplikasi",live_names-ref_names),("Keduanya",live_names&ref_names)]:
            output.append(f"<p><b>{title}</b><br>"+escape(" · ".join(sorted(names)))+"</p>")
        output.append("</details>")
        if page.locator('[role=dialog]').count():page.keyboard.press("Escape")
    assert not errors,errors
    (root/"apps/desktop/src-tauri/target/studio-controls-017.html").write_text("\n".join(output),encoding="utf8")
    print("Compared button labels on 65 pages")
    ref.close()
