import html from './studio.html.txt?raw'
import {decorate} from './motion'
import {apiClient as api, request} from '../lib/apiClient'
import {streamChatSSE} from '../lib/sseClient'
import {typeReply} from './typing'
import {bindPage} from './pages'
const q=(s,r=document)=>r.querySelector(s), all=(s,r=document)=>Array.from(r.querySelectorAll(s))
const doc=new DOMParser().parseFromString(html.replaceAll('.msg:nth-child(2)', '.msg.from-user'),'text/html')
document.documentElement.lang='id'
document.head.querySelectorAll('link').forEach(el=>el.remove())
document.head.append(...doc.querySelectorAll('style'))
document.body.replaceWith(doc.body)
const typingStyle=document.createElement('style')
typingStyle.textContent='@media(prefers-reduced-motion:no-preference){.timeline p[data-typing]::after{content:"▍";color:var(--accent,currentColor);animation:kilnCursor .75s steps(2) infinite}@keyframes kilnCursor{50%{opacity:0}}}'
document.head.append(typingStyle)
const sections=all('section[id^=p]')
let firstVisit=!location.hash
if(!location.hash.match(/^#p(?:[0-9]|[1-5][0-9]|6[0-4])$/))history.replaceState(null,'','#p0')
const motion=decorate()
const D=q('dialog'), db=localStorage
const node=(tag,txt='',cls='')=>{const e=document.createElement(tag);e.textContent=txt;e.className=cls;return e}
const templates=sections.map(s=>q('.frame',s).cloneNode(true))
for(const s of sections)q('.frame',s).replaceChildren()
let revision=0,current,filter=0,controller,job,attachments=new Map(),drafts=new Map()
const key=(name,value)=>value==null?db.removeItem('kiln.'+name):db.setItem('kiln.'+name,value)
const get=name=>db.getItem('kiln.'+name)||''
const title=(el,value)=>{if(el)el.textContent=value??'—'}
function go(i){ D.close(); document.body.classList.remove('drawer');if(location.hash==='#p'+i)return render();location.hash='p'+i }
function action(el,fn){
 if(!el)return
 el.removeAttribute('data-prism-click')
 el.onclick=async e=>{e.stopPropagation();if(el.disabled)return;el.disabled=true
 try{await fn(el,e)}catch(error){fail(error)}finally{el.disabled=false}}
 return el
}
const btn=(label,fn,cls='')=>action(node('button',label,cls),fn)
function modal(heading,...children){
 const row=node('div','','row');row.append(node('b',heading),node('div','','fill'),btn('Tutup ×',()=>D.close()))
 D.replaceChildren(row,node('hr'),...children);if(!D.open)D.showModal();D.scrollTop=0
}
function fail(error){modal('Kiln',node('p',error.message||String(error)))}
function line(label,detail,...actions){
 const e=node('div','','line'),fill=node('div','','fill')
 fill.append(node('b',label),node('br'),node('small',detail||''));e.append(fill,...actions);return e
}
function options(el,items,selected){
 if(!el)return
 el.replaceChildren(...items.map(([id,label])=>new Option(label,id)))
 if(items.some(([id])=>id===selected))el.value=selected
}
function menu(){
 const input=node('input','','menuQuery');input.placeholder='Cari di 65 layar…'
 modal('Kiln Prism',input,q('#menuT').content.cloneNode(true))
 input.oninput=()=>all('.menu button',D).forEach(b=>b.hidden=!b.textContent.toLowerCase().includes(input.value.toLowerCase()))
 input.onkeydown=e=>{if(e.key==='Enter')q('.menu button:not([hidden])',D)?.click()}
 input.focus()
}
function choose(c){key('conversation',c.id);key('project',c.project_id);filter=0;go(c.archived?13:0)}
async function mutate(c,kind){
 if(kind==='delete'){
   await api.deleteConversation(c.id,c.updated_at);drafts.delete(c.id)
   attachments.delete(c.id);if(get('conversation')===c.id)key('conversation',null)
 }else await api.updateConversation(c.id,{expected_updated_at:c.updated_at,[kind]:!c[kind]})
 D.close()
 if(location.hash==='#p13'&&kind!=='pinned')go(26);else await render()
}
function remove(c){
 modal('Hapus grup?',node('p','Grup “'+c.title+'”, pesan, dan riwayat prosesnya akan dihapus permanen. Berkas proyek tetap tersimpan.'),
 btn('Batal',()=>D.close()),btn('Hapus permanen',()=>mutate(c,'delete'),'danger'))
}
function groupMenu(c){
 if(!c)return go(12)
 const link=(label,id)=>btn(label,()=>{key('conversation',c.id);go(id)})
 modal(c.title,link('Info grup',13),link('Edit grup',14),link('Daftar grup',26),
 btn(c.pinned?'Lepas sematan':'Sematkan',()=>mutate(c,'pinned')),
 btn(c.archived?'Pulihkan':'Arsipkan',()=>mutate(c,'archived')),
 btn('Hapus grup',()=>remove(c),'danger'))
}
function groups(root,data){
 const rows=all('.item.group',root),proto=rows[0];if(!proto)return
 const anchor=document.createComment('groups');proto.before(anchor);rows.forEach(b=>b.remove())
 const list=node('div');anchor.after(list)
 const search=q('input',root)
 function draw(){
   list.replaceChildren()
   all('.plain',root).slice(0,3).forEach((b,j)=>b.classList.toggle('on',j===filter))
   const items=data.threads.filter(c=>(filter===2?c.archived:!c.archived&&(!filter||c.pinned))&&c.title.toLowerCase().includes(search?.value.toLowerCase()||''))
   for(const [i,c] of items.entries()){
    const row=node('div','','row'),b=rows[i%rows.length].cloneNode(true)
    b.classList.toggle('on',c.id===data.selected);b.style.minWidth='0';b.style.flex='1'
    b.title=c.title;b.removeAttribute('aria-label')
    title(q('b',b),(c.pinned?'◆ ':'')+c.title)
    title(q('small',b),new Date(c.updated_at).toLocaleTimeString('id-ID',{hour:'2-digit',minute:'2-digit'}))
    title(all('small',b).at(-1),c.last_message||c.description||'Belum ada pesan')
    const icon=q('.avatar',b)
    icon.title=c.initials||c.title.slice(0,2).toUpperCase()
    if(!q('svg',icon))title(icon,icon.title)
    action(b,()=>choose(c))
    const dots=btn('⋯',()=>groupMenu(c),'plain');dots.setAttribute('aria-label','Menu grup '+c.title);dots.style.cssText='font-size:20px;padding:5px;min-width:29px'
    row.append(b,dots);list.append(row)
   }
   if(!items.length)list.append(node('small','Belum ada grup.'))
 }
 if(search)search.oninput=draw
 all('[data-prism-click^="filterG"]',root).forEach((b,i)=>action(b,()=>{filter=i;draw()}))
 draw()
}
function chat(ctx){
 const {root,data,c,agents}=ctx,txt=q('#txt',root),timeline=q('.timeline',root)
 groups(q('.groups',root),data)
 title(q('#gn',root),c?.title||'Percakapan')
 title(q('#sub',root),c?((c.member_ids?.length||1)+' agen · '+(data.projects.find(p=>p.id===c.project_id)?.name||'Tanpa proyek')):'Buat grup untuk memulai')
 title(q('.chat header .avatar',root),c?.initials||c?.title.slice(0,2).toUpperCase()||'K')
 const msg=q('.msg',timeline),other=all('.msg',timeline)[1]
 timeline.replaceChildren()
 const shortTime=date=>date.toLocaleTimeString('id-ID',{hour:'2-digit',minute:'2-digit'})
 const today=new Date().toDateString()
 let lastDay
 function add(sender,body,id){
  const user=sender==='user',agent=agents.find(a=>a.id===id),name=user?'Kamu':agent?.display_name||'Kiln'
  const el=(user?msg:other).cloneNode(true);el.classList.toggle("from-user",user)
  title(q('b',el),name)
  title(q('.tag',el),user?'Kamu':id===c?.default_agent_id?'Koordinator':agent?.role||'Agen')
  const avatar=q('.avatar',el)
  if(user)title(avatar,name[0])
  else if(agent?.name!=='manager'){
   avatar.replaceChildren(motion.face(agent?.order??1))
   avatar.style.color=['#9d8bff','#4bdfc9','#ffab72','#67aeff'][(agent?.order??0)%4]
  }
  const p=q('p',el);p.style.whiteSpace='pre-wrap';title(p,body);timeline.append(el);timeline.scrollTop=timeline.scrollHeight;return el
 }
 for(const m of data.messages){
  const time=new Date(m.created_at),day=time.toDateString()
  if(day!==lastDay){
   const date=node('center')
   date.append(node('small',day===today?'HARI INI':time.toLocaleDateString('id-ID')))
   timeline.append(date);lastDay=day
  }
  title(q('small',add(m.sender_type,m.content,m.sender_id)),shortTime(time))
 }
 const side=q('article',root),budget=Math.min(c?.context_limit||32768,data.settings.context_limit),used=data.tokens||0
 const latest=data.runs[0],rows=all('.line',side)
 title(q('.tag',side),latest?.status||'—')
 const members=agents.filter(a=>c?.member_ids?.includes(a.id))
 let running=data.runs.find(r=>r.conversation_id===c?.id&&['planning','running'].includes(r.status))
 if(running){
  txt.placeholder='Kirim arahan baru untuk mengulang rencana tim dengan perubahanmu…'
  const seen=new Set(data.messages.map(m=>m.id))
  const progress=node('small','Manager sedang menyusun tugas…')
  timeline.after(progress)
  let queue=Promise.resolve()
  const poll=async()=>{
   if(!root.isConnected||!running)return
   try{
    const state=await api.getWorkflow(running.id)
    const list=await api.listMessages(c.id)
    if(!root.isConnected)return
    const pos=timeline.scrollTop,follow=timeline.scrollHeight-pos-timeline.clientHeight<70
    for(const m of list)if(!seen.has(m.id)){
     seen.add(m.id)
     queue=queue.then(async()=>{
      if(!timeline.isConnected)return
      const pinned=timeline.scrollTop,atEnd=timeline.scrollHeight-pinned-timeline.clientHeight<75
      const row=add(m.sender_type,m.sender_type==='user'?m.content:'',m.sender_id)
      title(q('small',row),shortTime(new Date(m.created_at)))
      if(!atEnd)timeline.scrollTop=pinned
      if(m.sender_type!=='user'){
       title(progress,q('b',row).textContent+' sedang mengetik…')
       await typeReply(q('p',row),timeline).finish(m.content)
      }
     })
    }
    if(!follow)timeline.scrollTop=pos
    title(q('.tag',side),state.status)
    const step=state.tasks.find(t=>['running','queued'].includes(t.status))
    title(progress,step?step.assigned_agent_name+' sedang bekerja…':'Manager sedang meninjau…')
    if(!['planning','running'].includes(state.status)){
     running.status=state.status;running=null;queue.finally(()=>progress.remove());txt.placeholder='Kirim pesan atau ketik @ untuk memanggil agen…'
     return
    }
   }catch{title(progress,'Menyambungkan kembali ke proses…')}
   setTimeout(poll,1200)
  }
  setTimeout(poll,500)
 }
 for(const agent of members){
  const model=c.policy.models[agent.id]||c.default_model_name||agent.model_preferences?.[0]?.model_name||data.settings.default_model||'Otomatis'
  const entry=line(agent.display_name,model,node('span',agent.id===c.default_agent_id?'Koordinator':agent.enabled?'Aktif':'Nonaktif',agent.enabled?'tag green':'tag'))
  rows[0].before(entry)
 }
 rows.forEach(el=>el.remove())
 q('.bar i',side).style.width=Math.min(100,used*100/budget)+'%'
 q('.bar + .row',side).firstChild.nodeValue=used.toLocaleString('id-ID')+' / '+budget.toLocaleString('id-ID')
 action(q('button',side),()=>{key('run',latest?.id);go(4)})
 all('button',side).at(-1).remove()
 const patch=()=>{key('project',c?.project_id);go(18)}
 for(const summary of data.patches)side.append(btn(summary,patch))
 if(!data.patches.length)side.append(btn('Pusat lampiran',()=>go(60)))
 if(data.patches.length){
  const card=node('div','','box')
  card.append(line(data.patches[0],'Menunggu izin',btn('Tinjau patch →',patch,'cta')))
  timeline.append(card)
 }
 if(!c)timeline.append(btn('＋ Grup baru',()=>go(12),'cta'))
 txt.value=drafts.get(c?.id)||''
 const suggest=q('#suggest',root)
 function mentions(){
  suggest.replaceChildren(...(members.some(a=>a.enabled&&a.name==='manager')&&members.length>1?[btn('@all',()=>{txt.value=txt.value.replace(/@$/,'')+'@all ';drafts.set(c?.id,txt.value);txt.focus();suggest.replaceChildren()})]:[]),...agents.filter(a=>a.enabled&&(!c?.member_ids||c.member_ids.includes(a.id))).map(a=>btn('@'+a.display_name,()=>{txt.value=txt.value.replace(/@$/,'')+'@'+(a.display_name.includes(' ')?'"'+a.display_name+'"':a.display_name)+' ';drafts.set(c?.id,txt.value);txt.focus();suggest.replaceChildren()})))
 }
 txt.oninput=()=>{drafts.set(c?.id,txt.value);if(txt.value.endsWith('@'))mentions();else suggest.replaceChildren()}
 all('[data-prism-click="mentions()"]',root).forEach(b=>action(b,mentions))
 title(q('#att',root),attachments.get(c?.id)?.name||'')
 const file=q('#attach',root)
 file.onchange=async()=>{const f=file.files[0];if(!f)return;if(!c?.policy.read_files)return fail('Akses berkas grup dinonaktifkan.');if(f.size>100000)return fail('Berkas maksimal 100 KB');ctx.attach(c?.id,await f.text(),f.name);title(q('#att',root),f.name+' \u00d7')}
 action(q('[data-prism-click="attach.click()"]',root),()=>file.click())
 action(q('#att',root),el=>{attachments.delete(c?.id);el.textContent='';file.value=''})
 const send=q('[data-prism-click="send()"]',root)
 const agentButton=all('button',root).find(el=>el.textContent.includes('Manager')&&el.textContent.includes('\u2304'))
 if(agentButton){
   title(agentButton,(agents.find(a=>a.id===c?.default_agent_id)?.display_name||'Agen')+' \u2304')
   action(agentButton,()=>{if(!c)return go(12)
    modal('Pilih agen',...agents.filter(a=>a.enabled&&(!c.member_ids||c.member_ids.includes(a.id))).map(a=>btn(a.display_name,async()=>{
      await api.updateConversation(c.id,{default_agent_id:a.id,expected_updated_at:c.updated_at})
      D.close();await render()
    })))
   })
 }
 action(send,async()=>{
  if(!c)return go(12)
  const content=[txt.value.trim(),attachments.has(c.id)?'[Lampiran Kiln]\n'+attachments.get(c.id).text:''].filter(Boolean).join('\n');if(!content||controller)return
  if(attachments.has(c.id)&&(running||/@(?:tag)?all\b/i.test(txt.value)))return fail('Kirim lampiran langsung ke agen yang memiliki izin baca berkas.')
  if(attachments.has(c.id)&&!c.policy.read_files)return fail('Akses berkas grup dinonaktifkan.')
  let resolved
  const body=txt.value.trim()
  const auto=members.length>1&&agents.find(a=>a.id===c.default_agent_id)?.name==='manager'&&c.policy.mode!=='cloud'
  if((auto||running||/(^|\s)@/.test(body))&&!attachments.has(c.id)){
   resolved=await api.orchestrateConversation(c.id,{content:body,client_mode:auto||!!running,revise_run:running?.id})
   if(resolved.workflow){
    drafts.delete(c.id);attachments.delete(c.id);key('run',resolved.workflow.id)
    txt.value=''
    if(root.isConnected){if(members.length>1)await render();else go(4)}
    return
   }
  }
  let cloudConsent
  const prefs={...data.settings,ai_mode:c.policy.mode||data.settings.agent_mode||data.settings.ai_mode}
  if(!data.projects.some(p=>p.id===c.project_id&&p.local_only)&&(prefs.ai_mode==='cloud'||prefs.ai_mode==='hybrid'&&prefs.allow_cloud_fallback)){
   if(data.settings.ai_mode==='local')return fail('Aktifkan Hybrid atau Cloud di Rute model terlebih dahulu.')
   if(attachments.has(c.id)&&!prefs.allow_cloud_code&&prefs.ai_mode==='cloud')return fail('Akses lampiran cloud dinonaktifkan di Rute model.')
   const provider=(await api.listCloudProviders()).filter(p=>p.enabled&&p.has_api_key&&p.default_model).sort((a,b)=>a.created_at.localeCompare(b.created_at))[0]
   if(provider){
    const approved=await new Promise(resolve=>{
     const pair=q('.pair',templates[55]).cloneNode(true)
     const details=all('small',pair)
     title(details[0],provider.display_name+' / '+provider.default_model+' / '+(provider.api_base||provider.provider_type))
     title(details[1],'Pesan, riwayat, memori grup dan instruksi agen. Biaya penyedia dapat berlaku.')
     title(details[2],prefs.allow_cloud_code?'Pola rahasia yang dikenali':'Pola rahasia, lampiran dan blok kode berpagar')
     title(q('h2',all('.box',pair)[1]),'Pesan saat ini')
     title(q('pre',pair),txt.value+(attachments.has(c.id)?'\n'+attachments.get(c.id).name:''))
     const [cancel,ok]=all('button',pair);title(cancel,'Batal');action(cancel,()=>D.close());action(ok,()=>{resolve(true);D.close()})
     modal('Izin cloud',pair)
     D.addEventListener('close',()=>resolve(false),{once:true})
    })
    if(!approved||!root.isConnected)return
    cloudConsent={provider_id:provider.id,model_name:provider.default_model,api_base:provider.api_base,provider_type:provider.provider_type}
   }else if(prefs.ai_mode==='cloud')return fail('Pilih penyedia cloud aktif di Koneksi penyedia.')
  }
  controller=new AbortController()
  const mentioned=agents.find(a=>a.enabled&&c.member_ids?.includes(a.id)&&[a.display_name,a.name].some(n=>(content+' ').toLowerCase().startsWith('@'+n.toLowerCase()+' ')))
  const target=resolved?.target_agent_id||mentioned?.id||c.default_agent_id
  if(attachments.has(c.id)&&agents.find(a=>a.id===target)?.config.tool_permissions.read_files===false){controller=null;return fail('Agen tidak memiliki izin baca berkas.')}
  const original=txt.value,attachment=attachments.get(c.id)
  let problem
  const me=add('user',content),reply=add('assistant','…',target),p=q('p',reply)
  title(q('small',me),shortTime(new Date()));title(q('small',reply),'')
  txt.value='';drafts.delete(c.id);attachments.delete(c.id);title(q('#att',root),'')
  let writer,complete
  try{await streamChatSSE({cloudConsent,conversationId:c.id,content,agentId:target,updateDefaultAgent:false,modelName:c.policy.models[target]||c.default_model_name||undefined,signal:controller.signal},{
   onQueued:t=>{job=t.job_id},onStarted:t=>{job=t.job_id;title(p,'')},onToken:t=>{writer??=typeReply(p,timeline,controller.signal);writer.append(t.delta)},
   onDone:t=>{writer??=typeReply(p,timeline,controller.signal);complete=writer.finish(t.content)},onError:t=>{writer?.stop();problem=t.message;title(p,t.message)},onCancelled:()=>{writer?.stop();title(p,'Dibatalkan')}
  });await complete}catch(e){if(e.name!=='AbortError')problem=e.message}finally{writer?.stop();controller=null;job=null;if(problem){drafts.set(c.id,original);if(attachment)attachments.set(c.id,attachment)}if(root.isConnected){await render();if(problem)fail(problem)}}
 })
 txt.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();send.click()}}
 action(q('[data-prism-click="stopRun()"]',root),async()=>{
  if(controller){
   const activeController=controller
   if(job)await api.cancelChatJob(job)
   activeController.abort()
   return
  }
  const active=data.runs.find(r=>r.conversation_id===c?.id&&['planning','running','paused'].includes(r.status))
  if(active){if(confirm('Batalkan '+active.title+'?')){await api.cancelWorkflow(active.id);await render()}}
  else modal('Proses',node('p','Tidak ada proses aktif.'))
 })
}

async function render(){
 const version=++revision,i=Number(location.hash.slice(2))||0,section=sections[i]
 if(!section)return go(0)
 if(current&&current.i!==i){sections[current.i].removeAttribute('data-ready');q('.frame',sections[current.i]).replaceChildren()}
 const root=templates[i].cloneNode(true)
 all('canvas.ribbon',root).forEach(el=>el.remove())
 all('button',root).forEach(el=>{if(el.textContent.trim()){el.removeAttribute('aria-label');el.removeAttribute('title')}})
 const main=q('main',root)||root
 for(const heading of all('h2',root))if(heading.textContent==='Anggaran grup')title(heading,'Konteks terakhir')
 const switchControl=(el,enabled,change)=>{
  const paint=value=>{title(el,value?'● Aktif':'○ Nonaktif');el.setAttribute('aria-pressed',String(value))}
  paint(enabled)
  action(el,async()=>{const next=el.getAttribute('aria-pressed')!=='true';if(change)await change(next);paint(next)})
  return ()=>el.getAttribute('aria-pressed')==='true'
 }
 const old=q('.frame',section)
 section.removeAttribute('data-ready')
 if(!old.childElementCount){
  const loading=node('main')
  old.inert=false
  const label=node('h1',q('footer',section)?.lastElementChild?.textContent||'Kiln')
  const status=node('p','Memuat…');status.setAttribute('role','status')
  loading.append(label,status)
  const sidebar=q('.side',root)?.cloneNode(true)
  if(sidebar){q('.groups',sidebar)?.replaceChildren();old.append(sidebar)}
  old.append(loading)
 }else old.inert=true
 try{
 const data=await request('/api/v1/studio/'+i+'?'+new URLSearchParams({group:get('conversation'),project:get('project')}))
 if(version!==revision)return
 const {agents,threads,projects,settings}=data
 if(firstVisit){
  firstVisit=false
  if(i===0&&!threads.length&&!projects.length&&!get('setupDone')){
   location.replace('#p11')
   return
  }
 }
 const labels=all('.grid .item',templates[1])
 const catalog=new Map(labels.map((el,index)=>[q('b',el).textContent,{index,category:q('small',el).textContent,description:q('p',el).textContent}]))
 for(const a of agents){
  const visual=a.is_builtin&&catalog.get(a.display_name)
  if(visual){a.category=visual.category;a.description=visual.description;a.order=visual.index}
 }
 agents.sort((a,b)=>(a.order??100)-(b.order??100))
 const c=threads.find(c=>c.id===data.selected),project=projects.find(p=>p.id===data.folder)
 const ctx={switchControl,attach:(id,text,name)=>attachments.set(id,{text,name}),root,main,i,data,agents,threads,projects,project,settings,c,api,request,node,line,action,btn,go,get,key,q,all,modal,fail,title,options,render,groupMenu,mutate,remove,choose,motion}
 if(i===0)chat(ctx)
 else if(i===26){
  groups(q('.box',main),data)
  const box=all('.box',main)[1]
  if(box){
   title(q('h2',box),c?.title||'Grup')
   title(q('.tag',box),c?.archived?'Arsip':c?.pinned?'Disematkan':c?.policy.mode||settings.ai_mode)
   title(q('em',box),projects.find(p=>p.id===c?.project_id)?.name||'Tanpa proyek')
   title(q('.hero h2',box),c?.description||c?.title||'Belum ada grup')
   title(q('.line b',box),agents.find(a=>a.id===c?.default_agent_id)?.display_name||'Pesan')
   title(q('small',box),c?.last_message||'Belum ada pesan')
   action(q('.cta',box),()=>c?choose(c):go(12))
   action(q('.line button',box),()=>{key('project',c?.project_id);go(c?.project_id?18:17)})
  }
 }else await bindPage(ctx)
 if(version!==revision)return
 current=ctx
 old.replaceWith(root)
 section.dataset.ready='true'
 window.dispatchEvent(new Event('resize'))
 if(i===0){const tl=q('.timeline',root);tl.scrollTop=tl.scrollHeight}
 }catch(e){
 if(version!==revision)return
 old.inert=false;old.replaceChildren(node('p',e.message),btn('Coba lagi',render))
 console.error(e)
 }
}
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-prism-click]')
 if(!b)return
 const act=b.dataset.prismClick,idx=Number(act.match(/\d+/)?.[0])
 if(act.startsWith('go('))return go(idx)
 if(act==='menu()')return menu()
 if(act==='profile()')return go(49)
 if(act==='groupMenu()')return groupMenu(current?.c)
 if(act==='fold()')return motion.fold()
 if(act==='motionSwitch()')return motion.motionSwitch()
 if(act.startsWith('theme(')){document.body.dataset.theme=String(idx);key('themeId',idx);return}
 if(act==='inspectChat()'){
  if(current?.i!==0){document.body.classList.toggle('hideInspect');return go(0)}
  if(innerWidth<=1100){const original=q('#p0 article'),copy=node('div');for(const el of original.children)copy.append(el.cloneNode(true));all('button',copy).forEach((el,j)=>action(el,()=>all('button',original)[j].click()));modal('Aktivitas',copy)}
  else document.body.classList.toggle('hideInspect')
  return
 }
 if(act==='flowPause()'){b.textContent=q('.network').classList.toggle('still')?'Putar aliran':'Jeda aliran';return}
 modal('Kiln',node('p','Aksi ini belum terhubung. Tidak ada perubahan yang disimpan.'))
})
document.onkeydown=e=>{if((e.ctrlKey||e.metaKey)&&['k','b'].includes(e.key.toLowerCase())){e.preventDefault();if(e.key.toLowerCase()==='k')menu();else motion.fold()}if(e.key==='Escape')document.body.classList.remove('drawer')}
window.addEventListener('hashchange',()=>{D.close();render()})
document.body.dataset.theme=get('themeId')||'0'
document.body.classList.toggle('compact',get('dense')==='1')
render()
