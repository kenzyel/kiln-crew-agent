"""Check viewport overflow and mobile navigation on a separate backend profile."""
import json


def layout(page,nav,output):
    rows=[]
    for width,height in [(390,780),(1024,768),(1920,1080)]:
        page.set_viewport_size({"width":width,"height":height})
        for i in range(65):
            nav(i)
            geometry=page.locator(f"#p{i}").evaluate("""section=>{
                const bounds=section.getBoundingClientRect()
                const main=section.querySelector('main, .chat')
                return {
                    viewport:document.documentElement.scrollWidth-document.documentElement.clientWidth,
                    section:Math.ceil(bounds.width),
                    panel:main?main.clientWidth:null,
                    overflow:main?main.scrollWidth-main.clientWidth:null
                }
            }""")
            rows.append(dict(page=i,width=width,**geometry))
        (output/"layout.json").write_text(json.dumps(rows,indent=1),encoding="utf8")
        print("LAYOUT",width,"document overflow",[r['page'] for r in rows[-65:] if r["viewport"]>1],
              "panel overflow",[r['page'] for r in rows[-65:] if (r["overflow"] or 0)>1],flush=True)
        if width==390:
            nav(0)
            page.locator("#p0 .fold").click()
            page.locator("body.drawer").wait_for()
            page.locator("#p0 .side").get_by_role("button",name="Proyek",exact=True).first.click()
            page.locator("#p2[data-ready=true]").wait_for()
            assert not page.locator("body.drawer").count()
            print("MOBILE DRAWER OK",flush=True)
    page.set_viewport_size({"width":1440,"height":900})
