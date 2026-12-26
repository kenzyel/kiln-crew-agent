"""Exercise controls on disposable data. Never send cloud or start transfers."""
import json


def exercise(page, rows, path):
    test="""async ({i,items})=>{
      const find=s=>document.querySelector(s),ready=n=>find('#p'+n+'[data-ready=true]')
      const wait=predicate=>new Promise((resolve,reject)=>{
        if(predicate())return resolve()
        const observer=new MutationObserver(()=>{if(predicate()){observer.disconnect();clearTimeout(timeout);resolve()}})
        const timeout=setTimeout(()=>{observer.disconnect();reject(Error('timeout '+location.hash))},12000)
        observer.observe(document.body,{childList:true,subtree:true,attributes:true})
      })
      const visit=async n=>{
        if(!ready(n)||location.hash!=='#p'+n){location.hash='p'+n;await wait(()=>ready(n))}
      }
      const results={}
      for(const {j,action,label,motion,disabled} of items){
        if(disabled)continue
        try{
          await visit(i)
          const el=ready(i).querySelectorAll('button')[j]
          if(!el)throw Error('missing button')
          const explicit=el.dataset.prismClick
          if(explicit&&explicit!==action)throw Error('layout changed')
          const click=()=>{el.click();if(find('dialog[open]')?.textContent.includes('belum terhubung'))throw Error('unbound')}
          const navigate=async n=>{click();await wait(()=>ready(n)&&location.hash==='#p'+n)}
          if(action.startsWith('go('))await navigate(Number(action.match(/[0-9]+/)[0]))
          else if(action==='profile()')await navigate(49)
          else if(action==='menu()'||action==='groupMenu()'){
            click()
            if(!find('dialog[open] button'))throw Error('empty menu')
            find('dialog').close()
          }else if(action==='fold()'||motion||action==='motionSwitch()'){
            const before=document.body.className
            click();if(document.body.className===before)throw Error('no toggle');click()
          }else if(action.startsWith('theme(')){
            click();if(document.body.dataset.theme!==action.match(/[0-9]+/)[0])throw Error('theme')
            if(action==='theme(2)')el.closest('main').querySelector('[data-prism-click="theme(0)"]').click()
          }else if(action==='inspectChat()'){
            if(i===0){const before=document.body.className;click();if(before===document.body.className)throw Error('panel');click()}
            else {await navigate(0);find('#p0 .inspect').click()}
          }else if(i===39&&label.startsWith('Detail'))await navigate(40)
          else if((i===43&&label==='Uji')||(i===5&&label==='Detail'))await navigate(44)
          else if(i===1&&label==='Detail')await navigate(16)
          else if(i===1&&label==='+ Grup')await navigate(12)
          else if(i===1&&label.includes('Aktif')){
            const change=async element=>{element.click();await wait(()=>!element.isConnected&&ready(1))}
            await change(el)
            const toggled=ready(1).querySelectorAll('button')[j]
            if(!toggled.textContent.includes('Nonaktif'))throw Error('disable')
            await change(toggled)
            if(!ready(1).querySelectorAll('button')[j].textContent.includes('Aktif'))throw Error('restore')
          }else if((i===52&&['Utama','Sekunder'].includes(label))||(i===3&&label==='Salin')){
            click();await wait(()=>!el.disabled)
            const dialog=find('dialog[open]')
            if(dialog&&!dialog.textContent.includes('CSS disalin'))throw Error('clipboard denied')
            dialog?.close()
          }else if(i===47&&label.includes('aliran')){
            const before=el.textContent;click();if(el.textContent===before)throw Error('pause');await wait(()=>!el.disabled);click()
          }else if(el.getAttribute('aria-pressed')!==null&&[11,12,14,15,17,34,36,37,46].includes(i)){
            const before=el.getAttribute('aria-pressed');click();await wait(()=>!el.disabled)
            if(el.getAttribute('aria-pressed')===before)throw Error('toggle')
            click();await wait(()=>!el.disabled)
          }else if(['Menu grup','Menu model','Ubah akses','Filter','Urutkan ⌄','Kategori ⌄','Per grup ⌄','•••','⋯','Manager ⌄','Berkas'].includes(label)){
            click();await wait(()=>find('dialog[open] button'));find('dialog').close()
          }else continue
          results[j]='passed'
        }catch(e){results[j]=String(e);find('dialog')?.close()}
      }
      return results
    }"""
    failures=[]
    page.context.grant_permissions(["clipboard-write"],origin=page.url.split("#")[0].rstrip("/"))
    for row in rows:
        i=row["page"]
        if i==39:
            # Finish catalog navigation with the same repo used by the variant checks.
            details=[b for b in row["live"] if b["label"].startswith("Detail")]
            if details:
                row["live"]=[b for b in row["live"] if b not in details]+details[::-1]
        result=page.evaluate(test,{"i":i,"items":row["live"]})
        row["live"].sort(key=lambda b:b["j"])
        for j,status in result.items():
            row["live"][int(j)]["click"]=status
            if status!="passed":failures.append((i,j,status))
        path.write_text(json.dumps(rows,ensure_ascii=False,indent=1),encoding="utf8")
        if i%5==0:print("MATRIX",i,failures[:4],flush=True)
    checked=[b["click"] for row in rows for b in row["live"] if "click" in b]
    print("MATRIX",len(checked),len(failures),ascii(failures)[:300],flush=True)
    assert not failures
