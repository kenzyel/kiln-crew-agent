from pathlib import Path
from playwright.sync_api import sync_playwright
import re, json, base64
source=Path.home()/"Downloads/Kiln-Prism-Studio.html"
out=Path(__file__).resolve().parents[1]/'src/app/prism'
out.mkdir(exist_ok=True)
raw=source.read_text(encoding="utf8")
png=re.search(r'data:image/png;base64,([^"]+)',raw)[1]
(out/'kiln.png').write_bytes(base64.b64decode(png))
with sync_playwright() as p:
 b=p.chromium.launch(channel="msedge")
 page=b.new_page()
 page.route("https://**",lambda route:route.abort())
 page.goto(source.as_uri()+"#p2")
 data=page.evaluate("""() => {
 const titles=Array.from(document.querySelector('#menuT').content.querySelectorAll('button'),e=>e.textContent.slice(3))
 const documents={}
 const parts=[],put=s=>{if(!parts.includes(s))parts.push(s);return parts.indexOf(s)}
 const rows=Array.from(document.querySelectorAll('section[id^=p]'),(sec,i)=>{
 let nav=sec.querySelector('nav.side')
 if(nav.querySelector('.groups') && !i) nav.querySelector('.groups').replaceChildren()
 const clean=el=>{
 let node=el.cloneNode(true)
 node.querySelectorAll('img').forEach(img=>img.src='__KILN__')
 node.querySelectorAll('script,iframe,object,embed,style,link,a').forEach(n=>n.remove())
 for(let n of [node,...node.querySelectorAll('*')]){
 for(let a of Array.from(n.attributes))if(a.name.startsWith('on')){
 if(a.name==='onclick')n.dataset.action=a.value==="demo()"?"copyStyle()":a.value
 n.removeAttribute(a.name)
 }
 }
 return node.innerHTML
 }
 if([25,49,52,54,57].includes(i)) documents[i]=clean(sec.querySelector("main"))
 return {title:titles[i],header:put(clean(sec.querySelector('header'))),side:put(clean(nav)),footer:put(clean(sec.querySelector('footer')).replace('SIMULASI','LOKAL'))}
 })
 return {rows,parts,documents,wave:document.querySelector('#p2 .hero svg').outerHTML}
}""")
 print(len(data['rows']),len(data['parts']),ascii(data['rows'][2]))
 print(set(re.findall('data-action="(.*?)"',''.join(data['parts']))))
 (out/'layout.json').write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding="utf8")
 css=page.locator('style').first.text_content().replace('section:target','section.current')
 (out/'studio.css').write_text(css.replace('body',':host'),encoding='utf8')
 b.close()
