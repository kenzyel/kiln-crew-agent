"""Compare real UI and original HTML. Requires Playwright, Pillow and local Edge."""
from pathlib import Path
from PIL import Image, ImageChops
import json, html, os

def compare(page, browser, root, errors):
    output=root/"apps/desktop/src-tauri/target/prism-report-017"
    output.mkdir(exist_ok=True,parents=True)
    width=int(os.getenv("KILN_VIEW_WIDTH","1440"))
    height=int(os.getenv("KILN_VIEW_HEIGHT","900"))
    if width!=1440 or height!=900:
        output=output.parent/f"prism-report-017-{width}"
        output.mkdir(exist_ok=True)
    viewport={"width":width,"height":height}
    page.set_viewport_size(viewport)
    ref=browser.new_page(viewport=viewport)
    ref.route("https://**",lambda r:r.abort())
    source=(Path.home()/"Downloads/Kiln-Prism-Studio.html").as_uri()
    ref.goto(source+"#p2")
    page.evaluate("localStorage.setItem('kiln.setup.v4','done')")
    page.reload()
    data=json.loads((root/"apps/desktop/src/app/prism/layout.json").read_text(encoding="utf8"))
    report=[]
    for i in [2,0,1,*range(3,65)]:
        ref.evaluate("(i)=>location.hash='p'+i",i)
        page.evaluate("(i)=>location.hash='p'+i",i)
        page.locator(f"#prism[data-page='{i}'] section#p{i}").wait_for()
        ref.locator(f"#p{i}").wait_for()
        page.wait_for_timeout(300)
        if i in [3,18,19,20] and width<=900:
            files=page.locator(".prism-workbench aside").first
            tabs=page.locator(".work-pane [role=tablist]")
            if files.is_visible():
                assert files.locator(".project-shortcuts").is_hidden()
                bounds=files.bounding_box()
                assert bounds["y"]+bounds["height"]<=tabs.bounding_box()["y"], i
                assert files.get_by_role("button",name="main.py",exact=True).is_visible(), i
        for label,tab in [('source',ref),('live',page)]:
            tab.screenshot(path=output/f'{label}-{i}.png',animations="disabled")
        with Image.open(output/f'source-{i}.png') as a, Image.open(output/f'live-{i}.png') as b:
            diff=ImageChops.difference(a.convert("RGB"),b.convert("RGB"))
            def ratio(img):
                r,g,b=img.split()
                return round(100*(1-ImageChops.lighter(ImageChops.lighter(r,g),b).histogram()[0]/(img.width*img.height)),3)
            pct=ratio(diff)
            header=ratio(diff.crop((0,0,width,72 if width>1000 else 64)))
        overflow=page.evaluate("document.documentElement.scrollWidth>innerWidth")
        report.append((i,data["rows"][i]["title"],pct,header,overflow))
        if page.locator('[role=dialog]').count():page.keyboard.press("Escape")
    report.sort()
    (output/'metrics.json').write_text(json.dumps(dict(rows=report,errors=errors),indent=2),encoding="utf8")
    (output/'index.html').write_text("""<!doctype html><meta charset=utf-8><title>Prism QA</title>
<style>body{background:#080a18;color:white;font:16px system-ui;margin:2%}img{width:49%}h2{font-size:16px}</style>
<h1>Prism Studio · WIDTH × HEIGHT</h1><p>Kiri HTML asli · Kanan aplikasi dengan database uji. Persentase menunjukkan piksel berbeda termasuk data dinamis.</p>""".replace("WIDTH",str(width)).replace("HEIGHT",str(height))+
    "".join(f'<h2 id="p{i}">#{i} {html.escape(title)} · layar {pct}% · header {header}% · overflow {overflow}</h2><a href="source-{i}.png"><img loading=lazy src="source-{i}.png"></a> <a href="live-{i}.png"><img loading=lazy src="live-{i}.png"></a>' for i,title,pct,header,overflow in report),encoding="utf8")
    print("Comparisons",len(report),"exact",sum(r[2]==0 for r in report),"overflow",sum(r[4] for r in report),"errors",errors)
    assert not errors and not any(r[4] for r in report)
    ref.close()
