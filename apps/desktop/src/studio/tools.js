import {modelPage} from './models'
export async function toolsPage(ctx){
 const {root,main,i,data,agents,threads,project,settings,c,api,node,line,action,btn,go,get,key,q,all,modal,title,options,render,boxes,inputs,selects,buttons,hero,find,link,say,active,models,modelOptions,threadOptions,agentOptions}=ctx
 const [a,b]=boxes, put=(e,...items)=>e?.replaceChildren(...items), on=(label,fn)=>action(find(label),fn)
 const group=(tag,...children)=>{const e=node('div','',tag);e.append(...children);return e}
 const panel=(label,...items)=>group('box',node('h2',label),...items)
 const field=(label,value='',type='text')=>{const e=node('input');e.placeholder=label;e.setAttribute('aria-label',label);e.type=type;e.value=value;return e}
 const pick=(label,items,value)=>{const e=node('select');e.setAttribute('aria-label',label);options(e,items,value);return e}
 const update=async patch=>{await api.patchSettings(patch);await render();say('Pengaturan tersimpan.')}
 const saveFile=(name,obj)=>{const el=node('a');el.href=URL.createObjectURL(new Blob([JSON.stringify(obj,null,2)],{type:'application/json'}));el.download=name;el.click();setTimeout(()=>URL.revokeObjectURL(el.href),5000)}
 const toggle=(el,enabled)=>{el.setAttribute('aria-pressed',String(enabled));title(el,enabled?'● Aktif':'○ Nonaktif')}
 const switcher=(name,initial)=>{const e=btn('',()=>toggle(e,e.getAttribute('aria-pressed')!=='true'),'plain');e.setAttribute('aria-label',name);toggle(e,initial);return e}
 const yes=el=>el.getAttribute('aria-pressed')==='true'
 const modes=[['local','Lokal'],['hybrid','Hybrid'],['cloud','Cloud']]
 Object.assign(ctx,{a,b,put,on,group,panel,field,pick,update,saveFile,switcher,yes})
 if([54,57,51].includes(i))return
 if(i===25){
  const [state,calls,orders]=await Promise.all([api.getRuntimeStatus(),api.listToolCalls(),api.listApprovals({status:'pending'})])
  const snapshots=[
   ['SQLite',state.db_ok?'Terhubung':'Periksa basis data'],
   [threads.length+' grup','Grup aktif dan arsip'],
   ['Ollama',state.ollama.connected?'Terhubung':'Offline'],
   ['Rute AI',settings.ai_mode],
   [orders.length+' permintaan','Izin satu kali'],
   ['Perubahan berkas',calls.filter(t=>t.tool_name==='file_write'&&t.status==='completed').length+' diterapkan'],
   ['Konteks',settings.context_limit+' token'],
   ['Anggaran',settings.monthly_budget_usd==null?'Tanpa batas bulanan':'$'+settings.monthly_budget_usd],
   ['Riwayat alat',calls.length+' tindakan']]
  boxes.forEach((box,j)=>{title(q('em',box),'STATUS');title(q('h2',box),snapshots[j][0]);title(q('p',box),snapshots[j][1])})
  q('.bar i',a).style.width=state.db_ok?'100%':'0%'
  const launch=find('Jalankan alat');launch.disabled=false;action(launch,()=>go(7))
  on('Mode lokal',()=>update({ai_mode:'local',allow_cloud_fallback:false}))
  on('Coba lagi',render);return
 }
 if(i===49){return}
 if(i===52){for(const button of buttons)action(button,async()=>{const style=getComputedStyle(button);await navigator.clipboard.writeText('background: '+style.background+'; color: '+style.color+';');say('CSS disalin.')});return}
 if(i===9){
  selects[0].selectedIndex=Number(get('themeId')||0);selects[1].selectedIndex=Number(get('dense')||0)
  options(selects[2],[['local','Ollama'],['hybrid','Hybrid'],['cloud','Cloud']],settings.ai_mode)
  on('Simpan',async()=>{await api.patchSettings({ai_mode:selects[2].value,...(selects[2].value==='local'?{allow_cloud_fallback:false}:{})})
  key('themeId',selects[0].selectedIndex);document.body.dataset.theme=get('themeId')
  key('dense',selects[1].selectedIndex);document.body.classList.toggle('compact',get('dense')==='1');say('Pengaturan tersimpan.')});return
 }
 if(i===8||i===37){
  const items=await api.servers()
  const edit=id=>{key('server',id);go(37)}
  if(i===8){
    title(q('em',hero),'FASE 8　 /　 MCP LOKAL')
    action(q('button',hero),()=>edit(''))
    const launch=async s=>{
     const route='/api/v1/mcp/'+s.id
     const names=await ctx.request(route+'/tools')
     if(!names.length)return say('Tidak ada alat berkas yang diizinkan.')
     const tool=pick('Alat',names.map(n=>[n,n])),path=field('Jalur relatif terhadap root'),content=node('textarea')
     content.placeholder='Isi baru berkas';tool.onchange=()=>content.hidden=tool.value!=='write_file';tool.onchange()
     modal(s.name,tool,path,content,btn('Tinjau',async()=>{
      await ctx.request(route+'/propose',{method:'POST',body:JSON.stringify({name:tool.value,path:path.value,content:content.hidden?null:content.value})})
      go(7)
     },'cta'))
    }
    put(a,...items.map(s=>line(s.name,s.endpoint,...(s.enabled?[btn('Alat',()=>launch(s))]:[]),btn(s.enabled?'● Aktif':'○ Nonaktif',async()=>{await api.saveServer({...s,enabled:!s.enabled});await render()}),btn('Kelola',()=>edit(s.id)))))
    if(!items.length)a.append(node('p','Belum ada server MCP.'))
    return
  }
  const s=items.find(x=>x.id===get('server'))
  inputs[0].value=s?.name||'';inputs[1].value=s?.endpoint||'';inputs[1].placeholder='http://localhost:8080/mcp';inputs[2].value=s?.root||''
  options(selects[0],[['','Tanpa grup'],...threadOptions],s?.group_id)
  const read=switcher('Baca',s?.read??true),write=switcher('Tulis',!!s?.write)
  all('.line button',b).forEach((el,j)=>el.replaceWith(j?write:read))
  const values=()=>({id:s?.id,name:inputs[0].value,endpoint:inputs[1].value,root:inputs[2].value,group_id:selects[0].value||null,read:yes(read),write:yes(write),enabled:s?.enabled??true})
  on('Uji koneksi',async()=>{const r=await api.testServer(values());say(r.name+' · '+r.ms+' ms')})
  on('Simpan',async()=>{await api.saveServer(values());go(8)})
  if(s)b.append(btn('Hapus',async()=>{if(confirm('Hapus koneksi ini?')){await api.deleteServer(s.id);go(8)}}))
  b.append(node('small','Alat berkas memerlukan root proyek dan grup yang sesuai. Hanya gunakan server lokal tepercaya. Setiap pemanggilan memerlukan izin.'));return
 }
 if(i===10){
  const health=await api.getHealth()
  title(q('.hero p',main),'Kiln Prism · '+(health.version||'Windows'))
  title(q('small',a),health.version)
  on('Periksa',async()=>say('Backend '+(await api.getHealth()).status+' · '+health.version+' · Pembaruan manual melalui paket privat.'))
  on('Detail',()=>say('Kiln Crew Agent · Pengujian privat. Logo dan aset Kiln milik pemilik proyek. Lisensi dependensi tercantum dalam inventaris rilis.'))
  ctx.switchControl(find('○ Nonaktif'),get('diagnostics')==='1',value=>key('diagnostics',Number(value)))
  title(ctx.all('small',b)[1],'Sertakan profil perangkat dalam ekspor lokal');return
 }
 if(i===11){
  const [device,state]=await Promise.all([api.device(),api.listModels()])
  for(const [id,label] of modes){
   find(label).classList.toggle('on',id===settings.ai_mode)
   on(label,()=>update({ai_mode:id,...(id==='local'?{allow_cloud_fallback:false,agent_mode:null}:{})}))
  }
  const details=all('small',a)
  title(details[0],settings.ollama_base_url);title(q('.tag',a),state.connected?'Terhubung':'Offline')
  title(ctx.all('.line b',a)[1],device.ram?'RAM '+(device.ram/1073741824).toFixed(1)+' GB':device.os)
  title(details[1],settings.resource_mode);title(details[2],'Ollama · '+state.models.length+' model')
  on('Uji koneksi',async()=>say((await api.testOllamaConnection(settings.ollama_base_url)).connected?'Terhubung':'Offline'))
  const allow=ctx.switchControl(find('○ Nonaktif'),settings.allow_cloud_code)
  Object.assign(inputs[0],{type:'number',min:512,max:32768,required:true,value:settings.context_limit})
  options(selects[0],[['manual','Lokal · manual']])
  on('Buka grup',async()=>{if(!inputs[0].reportValidity())return;await api.patchSettings({allow_cloud_code:allow(),context_limit:+inputs[0].value});key('setupDone','1');go(26)});return
 }
 if(i===35){
  const backups=await api.backups()
  const toggles=all('.line button',a)
  const share=ctx.switchControl(toggles[0],settings.ai_mode!=='local')
  action(toggles[1],()=>say('Sensor rahasia sebelum pengiriman selalu aktif.'))
  options(selects[0],[['manual','Manual']]);options(selects[1],[['manual','Manual']])
  on('Simpan',()=>update(share()?{ai_mode:settings.ai_mode==='local'?'hybrid':settings.ai_mode}:{ai_mode:'local',allow_cloud_fallback:false,agent_mode:null}))
  on('Cadangkan',async()=>{await api.backup();await render();say('Cadangan lokal dibuat.')})
  const exportBtn=find('Ekspor contoh')
  title(exportBtn,'Ekspor')
  action(exportBtn,async()=>saveFile('kiln.json',{health:await api.getHealth(),mode:settings.ai_mode,...(get('diagnostics')==='1'?{device:await api.device()}:{})}))
  on('Pulihkan',()=>modal('Cadangan lokal',...(backups.items.length?backups.items.map(item=>line(item.id,item.size+' B',btn('Pulihkan',async()=>{if(confirm('Pulihkan setelah aplikasi dimulai ulang?')){await api.restore(item.id);await render();say('Pemulihan dijadwalkan.')}}))):[node('p','Belum ada cadangan.')])) )
  if(backups.state==='pending')b.append(btn('Batalkan pemulihan',async()=>{await api.cancelRestore();await render()}))
  return
 }
 if(i===36){
  options(selects[0],modes,settings.ai_mode)
  const localModels=[['','Otomatis'],...await models()]
  options(selects[1],localModels,settings.default_model);options(selects[2],localModels,settings.coding_model)
  options(selects[3],[['','Ikuti grup'],['local','Lokal saja'],['cloud','Cloud']],settings.agent_mode)
  const [fb,send,redact]=all('.line button',b)
  const fallback=ctx.switchControl(fb,settings.allow_cloud_fallback),allow=ctx.switchControl(send,settings.allow_cloud_code)
  action(redact,()=>say('Sensor pola rahasia selalu aktif.'))
  title(ctx.all('small',b)[1],'Blok kode berpagar dan lampiran')
  const budget=field('Anggaran bulanan USD',settings.monthly_budget_usd??'','number')
  budget.min=0;budget.step='any'
  q('.menu',b).before(line('Anggaran bulanan USD','',budget))
  on('Simpan',()=>update({ai_mode:selects[0].value,default_model:selects[1].value||null,coding_model:selects[2].value||null,agent_mode:selects[0].value==='local'?null:selects[3].value||null,allow_cloud_code:allow(),allow_cloud_fallback:selects[0].value==='hybrid'&&fallback(),monthly_budget_usd:budget.value===''?null:Number(budget.value)}));return
 }
 if([6,34,50].includes(i)){
  const d=await api.device(),gb=n=>n==null?'—':(n/1073741824).toFixed(1)+' GB'
  const gpu=d.gpus[0],vram=gpu?gb((gpu.total-gpu.free)*1048576)+' / '+gb(gpu.total*1048576):'—'
  const ram=d.ram?gb(d.ram-d.available)+' / '+gb(d.ram):'—'
  const memory=d.ram?100*(d.ram-d.available)/d.ram:0
  if(i===34){
   const profiles=['balanced','conservative','performance','cloud']
   const index=settings.ai_mode==='cloud'?3:profiles.indexOf(settings.resource_mode)
   title(q('em',hero),d.os);title(q('h1',hero),selects[0].options[index].text)
   title(q('p',hero),d.threads+' CPU · RAM '+gb(d.ram)+' · VRAM '+vram+' · Disk '+gb(d.free_disk))
   on('Deteksi ulang',render)
   selects[0].selectedIndex=index
   for(const [j,value,min,max] of [[0,settings.max_local_concurrency,1,4],[1,settings.context_limit,512,32768]])Object.assign(inputs[j],{type:'number',min,max,value,required:true})
   selects[0].onchange=()=>{const j=selects[0].selectedIndex;inputs[0].value=j===2?2:1;inputs[1].value=[8192,4096,16384,8192][j]}
   const fallback=ctx.switchControl(find('○ Nonaktif'),settings.allow_cloud_fallback)
   selects[1].parentElement.replaceWith(line('Kurangi konteks','Ubah batas konteks untuk proses baru',link('Model saya',43)))
   on('Simpan',async()=>{
    if(!inputs.every(el=>el.reportValidity()))return
    const profile=profiles[selects[0].selectedIndex]
    if(fallback()&&settings.ai_mode==='local'&&!confirm('Aktifkan Hybrid untuk fallback cloud dengan izin per pesan?'))return
    await update({resource_mode:profile==='cloud'?settings.resource_mode:profile,ai_mode:profile==='cloud'?'cloud':fallback()?'hybrid':'local',max_local_concurrency:+inputs[0].value,context_limit:+inputs[1].value,allow_cloud_fallback:fallback()&&profile!=='cloud'})
   });return
  }
  const {daily,groups,queued,active:running}=data.usage,days=Object.entries(daily),[ins,outs]=days.at(-1)[1]
  if(i===50){
   const values=[d.cpu_percent,gpu?.percent,memory]
   values.forEach((v,j)=>{title(q('h1',boxes[j]),j===2?ram:v==null?'—':v+'%');q('.bar i',boxes[j]).style.width=(v||0)+'%'})
   const box=boxes[3],history=[]
   title(q('.tag',box),'CPU · %')
   const meter=q('.spectrum',box)
   const draw=v=>{if(v==null){put(meter,node('small','CPU tidak tersedia'));return}
    history.push(v);if(history.length>70)history.shift()
    put(meter,...history.map(n=>{const bar=node('i');bar.style.cssText='height:'+n+'%;animation:none';bar.title=n+'%';return bar}))}
   draw(d.cpu_percent)
   const refresh=async()=>{if(!box.isConnected)return;try{const next=await api.device();draw(next.cpu_percent);title(q('h1',a),next.cpu_percent==null?'—':next.cpu_percent+'%');q('.bar i',a).style.width=(next.cpu_percent||0)+'%'}catch{return}setTimeout(refresh,3000)}
   setTimeout(refresh,3000)
   const details=all('small',box);title(details[0],vram);title(details[1],(ins+outs)+' · '+queued+' dalam antrean');return
  }
  const u=await api.getUsageSummary(),chart=boxes[3],system=boxes[4]
  ;[[ins+outs,ins+' masuk · '+outs+' keluar'],['$'+u.current_month_cloud_spend_usd,u.month_label],[queued+running,running+' aktif · '+queued+' menunggu']].forEach(([v,label],j)=>{title(q('h1',boxes[j]),v);boxes[j].lastChild.nodeValue=label})
  const highest=Math.max(1,...days.map(([,pair])=>pair[0]+pair[1]))
  all(':scope > div:nth-child(2) > div',chart).forEach((col,j)=>{
   const [day,[x,y]]=days[j]
   title(q('small',col),x+y);title(all('small',col)[1],day.slice(5))
   q('div',col).style.height=100*(x+y)/highest+'%'
  })
  const table=q('#usageTable',chart)
  const show=mode=>{
   put(table,...(mode?u.breakdown.map(r=>line(r.model_name,r.request_count+' permintaan · '+r.provider)):Object.entries(groups).map(([id,[tokens,count]])=>line(threads.find(t=>t.id===id)?.title||'Lainnya',tokens+' token · '+count+' permintaan'))))
   if(!table.children.length)table.append(node('small','Belum ada pemakaian.'))
  }
  show(false)
  const selector=q('button',chart)
  action(selector,()=>modal('Pemakaian',...['Per grup','Per model'].map((label,j)=>btn(label,()=>{show(j);title(selector,label+' ⌄');q('dialog').close()}))))
  const bars=all('.bar',system)
  bars[0].previousSibling.nodeValue='RAM　'+ram;bars[1].previousSibling.nodeValue='VRAM　'+vram
  q('i',bars[0]).style.width=memory+'%';q('i',bars[1]).style.width=(gpu?100*(gpu.total-gpu.free)/gpu.total:0)+'%'
  return
 }
 if(i===15||i===16){
  const agent=agents.find(x=>x.id===get('agent'))
  const duplicate=async()=>{const copy=await api.duplicateAgent((agent||active).id);key('agent',copy.id);go(15)}
  if(i===16){
   key('agent',active.id)
   title(q('h1',hero),active.display_name);title(q('p',hero),active.description||active.role)
   put(q('.avatar',hero),ctx.motion.face(agents.indexOf(active)%30))
   on('Tambahkan ke grup',()=>{key('member',active.id);go(12)})
   const cfg=active.config,details=all('small',a)
   title(details[0],active.model_preferences?.[0]?.model_name||'Otomatis')
   title(details[1],cfg.context_policy.max_context_tokens+' token · '+cfg.context_policy.max_history_messages+' pesan')
   title(details[2],cfg.memory_policy.enabled?'Grup aktif':'Nonaktif')
   const patch=async data=>{await api.updateAgent(active.id,data);await render()}
   ctx.switchControl(q('.plain',a),active.enabled,enabled=>patch({enabled}))
   ctx.switchControl(q('.plain',b),cfg.tool_permissions.read_files,read_files=>patch({config:{...cfg,tool_permissions:{...cfg.tool_permissions,read_files}}}))
   on('Duplikat',duplicate)
   return
  }
  inputs[0].value=agent?.display_name||'';inputs[1].value=agent?.role||''
  const prompt=q('textarea',main);prompt.value=agent?.system_prompt||''
  const model=selects[1];await modelOptions(model,agent?.model_preferences?.[0]?.model_name)
  const config=structuredClone(agent?.config||{})
  inputs[2].type='number';inputs[2].min=0;inputs[2].max=2;inputs[2].step=.1;inputs[2].value=config.temperature??.3
  options(selects[0],[['light','Ringan'],['standard','Standar'],['heavy','Berat']],config.resource_class||'standard')
  const limits=[20,10,3],history=config.context_policy?.max_history_messages||20
  if(!limits.includes(history))limits.push(history)
  options(selects[2],limits.map((n,j)=>[String(n),(['Tugas terkait','Ringkasan','Terbatas'][j]||'Riwayat')+' · '+n+' pesan']),String(history))
  selects[3].selectedIndex=config.memory_policy?.enabled?0:1
  const read=ctx.switchControl(q('.line button',b),config.tool_permissions?.read_files??true)
  const last=all('.line',b).at(-1)
  title(q('small',last),project?.name||'Hanya proyek terikat')
  const git=ctx.switchControl(q('button',last),config.tool_permissions?.git_read??true)
  title(q('b',last),'Akses Git proyek')
  const avatar=q('.avatar',a)
  const index=agents.findIndex(x=>x.avatar_key===(get('avatar')||agent?.avatar_key))
  put(avatar,ctx.motion.face(Math.max(0,index)%30))
  avatar.setAttribute('role','button');avatar.tabIndex=0;avatar.title='Katalog avatar'
  action(avatar,()=>go(53));avatar.onkeydown=e=>{if(e.key==='Enter'||e.key===' ')avatar.click()}
  on('Duplikat',duplicate)
  on('Simpan agen',async()=>{
   const body={config:{...config,temperature:Number(inputs[2].value),resource_class:selects[0].value,tool_permissions:{...config.tool_permissions,read_files:read(),git_read:git()},context_policy:{...config.context_policy,max_history_messages:Number(selects[2].value)},memory_policy:{enabled:selects[3].selectedIndex===0,scope:"conversation"}},display_name:inputs[0].value,role:inputs[1].value,system_prompt:prompt.value,avatar_key:get('avatar')||agent?.avatar_key||'AI',model_preferences:[{priority:1,provider:'ollama',model_name:model.value||null}]}
   const saved=agent?await api.updateAgent(agent.id,body):await api.createAgent({...body,category:'custom',name:'agent_'+crypto.randomUUID().slice(0,8)})
   key('agent',saved.id);key('avatar',null);go(16)
  });return
 }
 if(i===32){boxes.forEach((card,j)=>{card.tabIndex=0;const open=()=>{const roles=[/UI Designer|UX Researcher/i,/Frontend|Backend|QA Tester/i,/Researcher|Writer/i][j];key('member',agents.filter(a=>a.enabled&&roles.test(a.display_name)).map(a=>a.id).join(','));go(12)};card.onclick=open;card.onkeydown=e=>{if(e.key==='Enter')open()}});return}
 if(i===63){
  const input=inputs[0],initial=all('.item',a)
  const commands=all('button',q('#menuT').content)
  const show=()=>{
   all('.item',a).forEach(el=>el.remove())
   if(!input.value.trim())return a.append(...initial)
   for(const command of commands.filter(el=>el.textContent.toLowerCase().includes(input.value.trim().toLowerCase()))){
    const open=command.cloneNode(true)
    open.className='';title(open,'Buka')
    a.append(group('item',line(command.textContent.trim(),'Layar',open)))
   }
   for(const t of threads.filter(t=>t.title.toLowerCase().includes(input.value.toLowerCase())))a.append(group('item',line(t.title,'Grup',btn('Buka',()=>ctx.choose(t)))))
   for(const agent of agents.filter(t=>t.display_name.toLowerCase().includes(input.value.toLowerCase())))a.append(group('item',line(agent.display_name,'Agen',btn('Buka',()=>{key('agent',agent.id);go(16)}))))
  }
  input.oninput=show;input.onkeydown=e=>{if(e.key==='Enter')q('.item button',a)?.click()};return
 }
 return modelPage(ctx)
}
