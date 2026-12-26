import {toolsPage} from './tools'
export async function bindPage(ctx){
 const {root,main,i,data,agents,threads,projects,project,settings,c,api,request,node,line,action,btn,go,get,key,q,all,modal,fail,title,options,render,groupMenu,mutate,remove,choose,motion}=ctx
 const boxes=all('.box',main),inputs=all('input',main),selects=all('select',main),buttons=all('button',main),hero=q('.hero',main)
 const find=t=>buttons.find(b=>b.textContent.trim()===t)
 const link=(t,n)=>btn(t,()=>go(n))
 const say=t=>modal('Kiln',node('p',t))
 const update=async patch=>api.updateConversation(c.id,{expected_updated_at:c.updated_at,...patch})
 const active=agents.find(a=>a.id===get('agent'))||agents.find(a=>a.name==='manager')||agents[0]
 const models=async()=>{try{return (await api.listModels()).models.map(m=>[m.name,m.name])}catch{return []}}
 const modelOptions=async (s,id)=>options(s,[['','Otomatis'],...await models()],id)
 const threadOptions=threads.filter(t=>!t.archived).map(t=>[t.id,t.title])
 const agentOptions=agents.filter(a=>a.enabled).map(a=>[a.id,a.display_name])
 Object.assign(ctx,{boxes,inputs,selects,buttons,hero,find,link,say,update,active,models,modelOptions,threadOptions,agentOptions})
 if([13,14,30,38,45].includes(i)&&!c){main.replaceChildren(node('h1','Belum ada grup'),link('＋ Grup baru',12));return}
 if(i===12||i===14){
  const editing=i===14,g=editing?c:null
  const [name,icon,description,people,limit]=inputs
  const manager=agents.find(a=>a.name==='manager')
  name.value=g?.title||'';icon.value=g?.initials||'';description.value=g?.description||''
  name.maxLength=200;icon.maxLength=8;description.maxLength=500
  options(selects[0],[['','Tanpa proyek'],...projects.map(p=>[p.id,p.name])],editing?g.project_id:get('project'))
  options(selects[1],agentOptions,g?.default_agent_id||manager?.id)
  const roster=g?.member_ids||get('member').split(',')
  people.value=agents.filter(a=>roster.includes(a.id)&&a.id!==selects[1].value).map(a=>a.display_name).join(', ')
  const picker=btn('Pilih anggota',()=>{
   const names=people.value.split(',').map(t=>t.trim())
   const form=node('div','','grid')
   for(const [id,label] of agentOptions){
     const entry=node('label',label),check=node('input');check.type='checkbox';check.value=label
     check.disabled=id===manager?.id||id===selects[1].value;check.checked=check.disabled||names.includes(label);entry.prepend(check);form.append(entry)
   }
   modal('Anggota',form,btn('Terapkan',()=>{people.value=all('input:checked',form).map(x=>x.value).join(', ');q('dialog').close()},'cta'))
  })
  people.onclick=()=>picker.click()
  people.title='Klik untuk memilih anggota atau ketik nama dipisahkan koma'
  people.onkeydown=e=>{if(e.key==='ArrowDown')picker.click()}
  const access=ctx.switchControl(find('● Aktif'),g?.policy.read_files??true)
  options(selects[2],[['','Ikuti sistem · '+settings.ai_mode],['local','Lokal'],['hybrid','Hybrid'],['cloud','Cloud']],g?.policy.mode||'')
  await modelOptions(selects[3],g?.default_model_name)
  limit.type='number';limit.min='512';limit.max='32768';limit.value=g?.context_limit||4096
  selects[4].selectedIndex=g?.memory_enabled===false?1:0
  if(g?.project_id||g?.last_message)selects[0].disabled=true
  action(find('Simpan grup'),async()=>{
    const names=people.value.split(',').map(t=>t.trim().toLowerCase()).filter(Boolean)
    const members=names.map(n=>{const match=agents.find(a=>a.enabled&&[a.display_name.toLowerCase(),a.name].includes(n));if(!match)throw Error('Agen tidak ditemukan: '+n);return match.id})
    if(!name.value.trim()||!limit.value||!limit.checkValidity())throw Error('Isi nama grup dan batas token 512–32.768.')
    const policy={...g?.policy,mode:selects[2].value||null,read_files:access(),models:Object.fromEntries(Object.entries(g?.policy.models||{}).filter(([id])=>[manager.id,selects[1].value,...members].includes(id)))}
    const body={policy,title:name.value.trim(),initials:icon.value,description:description.value,project_id:selects[0].value||null,member_ids:[...new Set([manager.id,selects[1].value,...members])],default_agent_id:selects[1].value,default_model_name:selects[3].value||null,default_model_provider:selects[3].value?'ollama':null,memory_enabled:selects[4].selectedIndex===0,context_limit:Number(limit.value)}
    const saved=editing?await update(body):await api.createConversation(body)
    key('member',null);choose(saved)
  });return
 }
 if(i===13){
  title(q('em',hero),c.title+' / '+(c.member_ids?.length||1)+' AGEN')
  title(q('h1',hero),projects.find(p=>p.id===c.project_id)?.name||c.title)
  const [pin,archive,del]=all('button',hero)
  title(pin,c.pinned?'Lepas pin':'Sematkan');title(archive,c.archived?'Pulihkan':'Arsipkan')
  action(pin,()=>mutate(c,'pinned'));action(archive,()=>mutate(c,'archived'));action(del,()=>remove(c))
  boxes[0].replaceChildren(node('h2','Anggota & model'),node('p',c.description))
  for(const a of agents.filter(a=>c.member_ids?.includes(a.id)))boxes[0].append(line(a.display_name,a.id===c.default_agent_id?'Koordinator':'Anggota',btn(c.policy.models[a.id]||c.default_model_name||'Otomatis ⌄',()=>{key('agent',a.id);go(45)})))
  const cap=Math.min(c.context_limit||32768,settings.context_limit)
  q('.bar i',boxes[1]).style.width=Math.min(100,100*data.tokens/cap)+'%'
  q('.bar + .row',boxes[1]).firstChild.nodeValue=data.tokens.toLocaleString('id-ID')+' / '+cap.toLocaleString('id-ID')
  ctx.switchControl(find('● Aktif'),c.policy.read_files,async value=>{await update({policy:{...c.policy,read_files:value}});await render()})
  return
 }
 if(i===30){
  title(q('em',hero),c.title+' / '+(c.memory_enabled?'LOKAL':'MATI'))
  title(q('h2',hero),c.description||c.title);title(q('p',hero),c.group_memory||'Belum ada catatan grup.')
  const note=node('textarea');note.value=c.group_memory;note.maxLength=2000;note.setAttribute('aria-label','Memori grup')
  const sources=data.messages.slice(-2).map(m=>line('Pesan '+new Date(m.created_at).toLocaleTimeString('id-ID',{hour:'2-digit',minute:'2-digit'}),m.content.slice(0,90)))
  if(!sources.length)sources.push(line(c.title,'Belum ada pesan'))
  sources.at(-1).append(link('Diff',18))
  boxes[0].replaceChildren(node('h2','Sumber'),...sources)
  const enabled=ctx.switchControl(find('● Aktif'),c.memory_enabled)
  title(q('.line b',boxes[1]),'Gunakan memori grup')
  options(selects[0],[['recent','Pesan terbaru'],['fts5','Pencarian lokal FTS5']],c.policy.context_source)
  selects[0].title='FTS5 mencari di 500 pesan terakhir untuk chat lokal tanpa fallback cloud.'
  options(selects[1],[['30','30 hari'],['7','7 hari'],['0','Manual']],String(c.policy.history_days??0))
  selects[1].parentElement.firstChild.nodeValue='Rentang riwayat'
  selects[1].title='Membatasi usia pesan yang dikirim ke model. Riwayat asli tetap tersimpan.'
  note.rows=2;note.placeholder='Catatan grup'
  q('.line',boxes[1]).before(note)
  action(find('Simpan'),async()=>{await update({policy:{...c.policy,context_source:selects[0].value,history_days:+selects[1].value},memory_enabled:enabled(),group_memory:note.value});await render();say('Tersimpan.')});return
 }
 if(i===38){
  const run=data.runs[0]
  title(q('em',hero),c.title);title(q('h1',hero),run?.title||'Anggaran proses')
  title(q('p',hero),run?run.status+' · '+(run.current_step??0)+' langkah':'Berlaku untuk proses baru.')
  action(find('Lihat tugas'),()=>{key('run',run?.id);go(21)})
  const p=c.policy
  const limits=[[p.agent_limit,1,200],[c.step_limit,1,48],[p.retries,0,5],[p.revisions,0,3],[c.context_limit||settings.context_limit,512,32768],[p.timeout,5,1800],[p.cloud_budget??'',0,100000]]
  inputs.forEach((el,j)=>{const [value,min,max]=limits[j];Object.assign(el,{type:'number',min,max,step:j===6?'any':'1',required:j!==6,value})})
  action(find('Simpan & tinjau izin'),async()=>{
   if(!inputs.every(el=>el.reportValidity()))return
   const [agent_limit,step_limit,retries,revisions,context_limit,timeout,cloud_budget]=inputs.map(el=>el.value===''?null:Number(el.value))
   await update({step_limit,context_limit,policy:{...p,agent_limit,retries,revisions,timeout,cloud_budget}});go(7)
  });return
 }

 if(i===1||i===53){
  const grid=q('.grid',main),samples=Array.from(grid.children)
  grid.replaceChildren()
  let category=''
  const search=()=>all('.item',grid).forEach(card=>card.hidden=!!((category&&card.dataset.category!==category)||!card.textContent.toLowerCase().includes(inputs[0]?.value.toLowerCase()||'')))
  if(inputs[0])inputs[0].oninput=search
  action(find('Kategori ⌄'),()=>modal('Kategori',...['',...new Set(agents.map(a=>a.category))].map(cat=>btn(cat||'Semua',()=>{category=cat;search();q('dialog').close()}))))
  action(find('＋ Buat agen'),()=>{key('agent',null);go(15)})
  title(q('.tag',main),agents.filter(a=>a.is_builtin).length+' bawaan')
  agents.forEach((a,j)=>{
    const card=samples[j%samples.length].cloneNode(true);card.dataset.category=a.category;card.classList.add('item')
    q('.avatar',card)?.replaceChildren(motion.face(j%30))
    const open=()=>{key('agent',a.id);go(16)}
    if(i===53){card.replaceChildren(node('span','','avatar'),node('b',a.display_name));const icon=q('.avatar',card);icon.append(motion.face(j%30));icon.style.color='hsl('+((j*137+265)%360)+' 90% 75%)';action(card,()=>{key('avatar',a.avatar_key);go(15)})}
    else{
     title(q('b',card),a.display_name);title(q('small',card),a.category);title(q('p',card),a.description||a.role)
     const [toggle,detail,add]=all('button',card)
     title(toggle,a.enabled?'● Aktif':'○ Nonaktif')
     action(toggle,async()=>{await api.updateAgent(a.id,{enabled:!a.enabled});await render()})
     action(detail,open);action(add,()=>{key('member',a.id);go(12)})
    }
    grid.append(card)
  });return
 }
 if(i===2||i===27){
  const p=project
  title(q('em',hero),p?'FOLDER LOKAL':'BELUM ADA PROYEK')
  title(q('h1',hero),p?.name||'Buka proyek');title(q('p',hero),(p?.groups||0)+' grup terhubung')
  action(q('button',hero),()=>{key('project',p?.id);go(p?3:17)})
  if(i===2){
    all('.line',boxes[0]).forEach(el=>el.remove())
    for(const item of projects)boxes[0].append(line(item.name,item.root_path,btn('Buka',()=>{key('project',item.id);go(27)})))
  }else{
    boxes[0].replaceChildren(node('h2','Grup terkait'))
    for(const t of threads.filter(t=>t.project_id===p?.id))boxes[0].append(line(t.title,t.description,btn('Chat',()=>choose(t))))
    if(!p){boxes[1].replaceChildren(link('Buka proyek',17));return}
    const git=p.read_enabled?await api.getGitStatus(p.id).catch(()=>null):null
    title(q('em',hero),git?.is_git_repo?'GIT / '+(git.branch||'HEAD'):p.root_path)
    title(q('.line b',boxes[1]),git?.changed_files[0]?.path||p.name)
    title(q('.line small',boxes[1]),git?git.changed_files.length+' perubahan':'Git tidak tersedia')
    action(find('Diff'),async()=>modal('Diff',node('pre',(await api.getGitDiff(p.id)).diff||'Tidak ada perbedaan.')))
    action(find('Tinjau'),()=>go(59))
    const save=async patch=>{await api.updateProject(p.id,patch);await render()}
    ctx.switchControl(find('● Aktif'),p.read_enabled,value=>save({read_enabled:value}))
    action(find('Ubah akses'),()=>modal(p.name,node('p',p.root_path),btn(p.read_enabled?'Nonaktifkan akses':'Aktifkan akses',async()=>{await save({read_enabled:!p.read_enabled});q('dialog').close()}),
     btn(p.local_only?'Izinkan opsi cloud':'Hanya lokal',async()=>{await save({local_only:!p.local_only});q('dialog').close()})))
  }return
 }
 if(i===17){
  const read=ctx.switchControl(find('● Aktif'),true)
  inputs.forEach(el=>el.value='');options(selects[1],[['','Tidak sekarang'],...threads.filter(t=>!t.archived&&!t.project_id&&!t.last_message).map(t=>[t.id,t.title])])
  action(find('Buka proyek'),async()=>{
   const folder=await request('/api/v1/studio/folders',{method:'POST',body:JSON.stringify({read_enabled:read(),name:inputs[1].value,root_path:inputs[0].value,create:selects[0].selectedIndex===1})})
   key('project',folder.id)
   if(selects[1].value)await api.updateConversation(selects[1].value,{project_id:folder.id})
   go(27)
  });return
 }
 return toolsPage(ctx)
}
