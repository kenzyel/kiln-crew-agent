"""Compare local reference to real data and exercise navigation targets."""
import json
import os
from pathlib import Path


def audit(page, browser, out, nav):
    from PIL import Image, ImageChops
    from html import escape

    source = Path(os.environ.get("KILN_REFERENCE", Path.home()/"Downloads/Kiln-Prism-Studio.html"))
    page.emulate_media(reduced_motion="reduce")
    page.reload()
    page.locator("section[data-ready=true]").wait_for()
    ref=browser.new_page(viewport={"width":1440,"height":900}, reduced_motion="reduce")
    ref.route("http://**/*",lambda r:r.abort())
    ref.route("https://**/*",lambda r:r.abort())
    ref.goto(source.as_uri()+"#p0")
    style="*{animation:none!important;transition:none!important;caret-color:transparent!important}"
    ref.add_style_tag(content=style)
    page.add_style_tag(content=style)
    page.mouse.move(0,0)
    rows=[]
    inventory="""section=>[...section.querySelectorAll('button')].map((b,j)=>({
        j, motion:b.classList.contains("motion"), label:b.innerText.trim().slice(0,80)||b.getAttribute('aria-label')||b.title,
        action:b.dataset.prismClick||b.getAttribute('onclick')||(b.onclick?'listener':''),
        visible:!!b.getClientRects().length, disabled:b.disabled}))"""
    for i in range(65):
        nav(i)
        ref.evaluate("n=>location.hash='p'+n",i)
        ref.locator(f"#p{i}").wait_for()
        ref.screenshot(path=out/f"ref{i}.png",animations="disabled")
        page.screenshot(path=out/f"p{i}.png",animations="disabled")
        with Image.open(out/f"p{i}.png") as image, Image.open(out/f"ref{i}.png") as template:
            channels=ImageChops.difference(image.convert("RGB"),template.convert("RGB")).split()
            diff=ImageChops.lighter(channels[0],ImageChops.lighter(channels[1],channels[2]))
            mismatch=image.width*image.height-diff.histogram()[0]
            diff.save(out/f"diff{i}.png")
        live=page.locator(f"#p{i}").evaluate(inventory)
        orig=ref.locator(f"#p{i}").evaluate(inventory)
        geometry="""s=>Object.fromEntries([':scope > header','.frame','.side','aside','main','.chat','article','footer'].map(sel=>{
          const e=s.querySelector(sel)
          if(!e)return [sel,null]
          const rect=e.getBoundingClientRect(),css=getComputedStyle(e)
          return [sel,[rect.x,rect.y,rect.width,rect.height,css.display,css.fontFamily,css.fontSize,css.backgroundColor,css.padding,css.gap]]
        }))"""
        template_bounds=ref.locator(f"#p{i}").evaluate(geometry)
        live_bounds=page.locator(f"#p{i}").evaluate(geometry)
        bounds_changes=[selector for selector in template_bounds if template_bounds[selector]!=live_bounds[selector]]
        rows.append(dict(page=i,pixels=mismatch,original=orig,live=live,
                         layout={"source":template_bounds,"studio":live_bounds,"changed":bounds_changes}))
    ref.close()
    path=out/"audit.json"
    path.write_text(json.dumps(rows,ensure_ascii=False,indent=1),encoding="utf8")
    print("VISUAL",len(rows),"identical",sum(r["pixels"]==0 for r in rows),"buttons",sum(len(r["live"]) for r in rows),flush=True)
    print("UNBOUND",[(r["page"],ascii(b["label"])) for r in rows for b in r["live"] if not b["action"]][:15],flush=True)
    labels=json.loads((Path(__file__).parents[1]/"src/app/prism/layout.json").read_text(encoding="utf8"))["rows"]
    (out/"index.html").write_text("""<!doctype html><meta charset="utf-8"><title>Prism Studio 0.1.10</title>
<style>body{font:16px system-ui;color:#eee;background:#0a0c1b;margin:3%}img{width:100%}h2{margin-top:3em}a{color:#ac9eff}article{display:grid;grid-template-columns:1fr 1fr;gap:1em}</style>
<h1>Prism Studio 0.1.10 · 65 tampilan</h1><p>HTML asli di kiri, data uji lokal di kanan. Klik gambar untuk ukuran penuh. Perbedaan mencakup teks, animasi, keadaan data, dan tata letak.</p>"""+
        "".join(f'<h2 id="p{i}">{i} · {escape(labels[i]["title"])}</h2><a href="diff{i}.png">{r["pixels"]:,} piksel berbeda dari 1.296.000</a><article>'+''.join(f'<a href="{s}{i}.png"><img src="{s}{i}.png" loading="lazy"></a>' for s in ("ref","p"))+'</article>' for i,r in enumerate(rows)),encoding="utf8")
    if os.getenv("KILN_MATRIX"):
        from studio_matrix import exercise
        exercise(page,rows,path)
        if os.getenv("KILN_HUB"):
            from studio_recheck import recheck
            recheck(page,nav,out)
    if os.getenv("KILN_CLICKS"):
        for r in rows:
            i=r["page"]
            nav(i)
            for b in r["live"]:
                act=b["action"]
                if not act.startswith("go(") or not b["visible"] or b["disabled"]:continue
                target=int(act[3:-1])
                try:
                    button=page.locator(f"#p{i} button").nth(b["j"])
                    assert button.get_attribute("data-prism-click")==act
                    button.click(timeout=2400)
                    page.locator(f"#p{target}[data-ready=true]").wait_for(timeout=6000)
                    b["click"]="passed"
                except Exception as exc:
                    b["click"]=str(exc)[:230]
                    print("FAILED CLICK",i,b["j"],target,ascii(str(exc)[:130]),flush=True)
                    page.keyboard.press("Escape")
                nav(i)
            path.write_text(json.dumps(rows,ensure_ascii=False,indent=1),encoding="utf8")
            if i%10==0:print("CLICKS",i,flush=True)
        checks=[b["click"] for r in rows for b in r["live"] if "click" in b]
        print("NAVIGATION",checks.count("passed"),len(checks),flush=True)
        assert all(s=="passed" for s in checks)
