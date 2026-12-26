import {workPage} from './work'
export async function modelPage(ctx){
 const {main,i,data,settings,c,api,node,line,action,btn,go,get,key,q,all,modal,title,options,render,boxes,inputs,selects,hero,link,say,active,models,modelOptions,threadOptions,agentOptions,a,b,put,on,group,panel,field,pick,update}=ctx
 const local=async()=>pick('Model',await models(),get('model')||settings.default_model)
 const test=name=>{key('model',name);go(44)}
 const gb=n=>n==null?'—':(n/1073741824).toFixed(2)+' GB'
 const inspect=async name=>{
  const r=await api.checkModel(name)
  modal(name,...['chat','structured','tools'].map(k=>line(k,r[k].ms+' ms',node('span',r[k].passed?'Lulus':'Gagal','tag'))))
 }
 if(i===5||i===43){
  const state=await api.listModels()
  if(i===5){
   title(q('em',hero),settings.ai_mode.toUpperCase()+' / '+(state.connected?'OLLAMA':'OFFLINE'));title(q('h1',hero),state.models.length+' model tersedia')
   on('Deteksi lokal',async()=>{const fresh=await api.listModels();await render();say(fresh.connected?fresh.models.length+' model lokal':'Ollama offline')})
   put(a,q('.row',a),...state.models.map(m=>line(m.name,['Ollama',m.parameter_size,m.quantization_level].filter(Boolean).join(' · '),btn('Detail',()=>test(m.name)))),line('Impor GGUF','Melalui runtime yang mendukung',link('Impor',22)))
   put(b,q('.row',b),line('Ollama',state.base_url,link('Atur',33)),line('Cloud',settings.ai_mode,link('Hubungkan',33)),line('Model lokal',state.models.length+' tersedia',link('Model saya',43)));return
  }
  const [memory,d]=await Promise.all([ctx.request('/api/v1/models/resident-groups').catch(()=>null),api.device()])
  const resident=memory?.active
  ;[[resident?String(resident.length).padStart(2,'0'):'—',settings.max_local_concurrency+' inference'],[gb(d.free_disk),'Folder lokal'],['Ollama',state.connected?'Terhubung':'Offline']].forEach(([v,detail],j)=>{title(q('h1',boxes[j]),v);boxes[j].lastChild.nodeValue=detail})
  const list=boxes[3]
  put(list,...state.models.map(m=>{
   const owner=resident?.find(name=>name===m.name||memory.aliases[name]?.includes(m.name))
   const shared=owner?[owner,...memory.aliases[owner]]:[]
   const load=btn(owner?'Unload':'Load',async()=>{
    if(shared.length>1&&!confirm('Model berbagi bobot di memori. Unload memengaruhi '+shared.join(', ')+'. Lanjutkan?'))return
    await api.residentModels(owner||m.name,!owner);await render()
   },'loadBtn')
   if(shared.length>1)load.title='Berbagi memori dengan '+shared.filter(n=>n!==m.name).join(', ')
   load.disabled=!resident
   return line(m.name,[m.parameter_size,m.quantization_level,gb(m.size_bytes)].filter(Boolean).join(' · '),group('row',load,btn('Uji',()=>test(m.name)),btn('•••',()=>modal(m.name,btn('Jadikan default',()=>update({default_model:m.name})),btn('Benchmark',()=>{key('model',m.name);go(23)}),link('Pasang ke agen',45)))))
  }))
  return
 }
 if(i===23){
  const model=await local()
  const grid=q('.grid',main)
  const cards=['Chat','JSON','Alat'].map(k=>group('box',node('em',k),node('h1','—'),node('small','Belum diuji')))
  const run=btn('Uji',async()=>{
   const results=[]
   model.disabled=true
   try{
   for(let n=0;n<3;n++){run.textContent='Uji '+(n+1)+' / 3';results.push(await api.checkModel(model.value))}
   ;['chat','structured','tools'].forEach((k,j)=>put(cards[j],node('em',k),node('h1',results.map(r=>r[k].ms).sort((a,b)=>a-b)[1]+' ms'),node('p',results.filter(r=>r[k].passed).length+' / 3 lulus')))
   }finally{run.textContent='Uji';model.disabled=false}
  })
  model.onchange=()=>cards.forEach(card=>{title(q('h1',card),'—');title(q('small,p',card),'Belum diuji')})
  run.disabled=!model.value;put(grid,...cards)
  const comparison=boxes.at(-1)
  put(comparison,q('.row',comparison),line('Model lokal','Ollama',model),line('Latensi median','3 proses per kemampuan',run))
  put(main,q('.row',main),grid,comparison);on('Pilih profil',()=>go(34));return
 }
 if(i===44||i===31){
  const model=await local(),prompt=i===44?inputs[0]:q('textarea',a)
  prompt.value='';prompt.placeholder='Pesan uji'
  const result=i===44?all('.msg p',a)[1]:q('p',b)
  title(result,'')
  if(i===31){
   title(q('h1',hero),active.display_name)
   title(q('.tag',hero),model.value||'Otomatis')
   title(q('h2',b),'Respons');title(q('small',b),'—');title(q('.tag',b),'—')
  }else{
   q('.chosen',a).replaceWith(model)
   const [me,reply]=all('.msg',a)
   title(q('b',me),'Kamu');title(q('.avatar',me),'K');title(q('p',me),'')
   title(q('.tag',reply),active.display_name)
   all('small',a).forEach(el=>title(el,'—'))
   Object.assign(inputs[1],{type:'number',min:0,max:2,step:0.1,required:true})
   Object.assign(inputs[2],{type:'number',min:512,max:settings.context_limit,value:Math.min(settings.context_limit,4096),required:true})
   title(q('b',b),'Performa');title(q('small',b),'—')
   on('Uji',()=>inspect(model.value))
  }
  on(i===44?'Kirim uji':'Jalankan uji',async()=>{
   if(!prompt.value.trim()||!inputs.every(el=>el.reportValidity()))return say('Periksa pesan dan parameter.')
   if(i===44){title(q('.msg p',a),prompt.value);title(q('small',a),new Date().toLocaleTimeString())}
   result.textContent='…'
   try{
    const r=await api.testAgentPrompt(active.id,{prompt:prompt.value,model_name:model.value||null,...(i===44?{temperature:+inputs[1].value,context_limit:+inputs[2].value}:{})})
    title(result,r.error||r.content)
    title(q('small',b),(r.latency_ms??'—')+' ms · '+(r.output_tokens??'—')+' token')
    if(i===44)title(all('small',a)[1],new Date().toLocaleTimeString())
    else title(q('.tag',b),r.status)
   }catch(e){title(result,e.message);throw e}
  })
  return
 }
 if(i===45){
  options(selects[0],threadOptions,c.id)
  const [thread,member,model,access]=selects
  const getGroup=()=>data.threads.find(t=>t.id===thread.value)
  const available=await models()
  const refresh=()=>{
   const t=getGroup(),members=agentOptions.filter(([id])=>t.member_ids?.includes(id))
   options(member,[['','Semua anggota'],...members],get('agent'))
   put(q('#assigned',b),...members.map(([id,name])=>line(name,t.policy.models[id]||t.default_model_name||'Otomatis')))
   member.onchange=()=>options(model,[['','Otomatis'],...available],member.value?t.policy.models[member.value]:t.default_model_name)
   member.onchange()
  }
  thread.onchange=refresh;refresh()
  access.onchange=()=>{if(access.selectedIndex===1)say('Kemampuan alat akan diuji saat penerapan. Setiap tindakan tetap memerlukan izin.')}
  on('Terapkan',async()=>{
   const t=getGroup(),name=model.value||null
   if(access.selectedIndex===1&&(!name||!(await api.checkModel(name)).tools.passed))return say('Model belum lolos pengujian alat.')
   const overrides={...t.policy.models}
   if(member.value){if(name)overrides[member.value]=name;else delete overrides[member.value]}
   await api.updateConversation(t.id,{expected_updated_at:t.updated_at,policy:{...t.policy,models:member.value?overrides:{}},...(!member.value?{default_model_name:name,default_model_provider:name?'ollama':null}:{})})
   key('conversation',t.id);key('agent',member.value);await render();say('Penugasan tersimpan.')
  });return
 }

 if(i===22){
  const state=await api.listModels(),source=selects[0],choices=pick('Model ID',state.models.map(m=>[m.name,m.name]),get('model')||settings.default_model)
  const file=field('Berkas GGUF','','file');file.accept='.gguf'
  const [model,limit,license,size]=inputs
  model.replaceWith(choices,file,model);model.value=''
  Object.assign(limit,{type:'number',min:512,max:32768,value:settings.context_limit,required:true})
  license.readOnly=size.readOnly=true
  const tags=all('.tag',b)
  const sync=()=>{
   const idx=source.selectedIndex,entry=state.models.find(m=>m.name===choices.value)
   file.hidden=idx!==2;model.hidden=idx===0||idx===2;choices.hidden=idx!==0
   license.value=idx===0?'Ollama':idx===2?file.files[0]?.name||'GGUF':source.value
   size.value=idx===0?gb(entry?.size_bytes):idx===2?gb(file.files[0]?.size):'—'
   tags.forEach(t=>title(t,'Belum diuji'))
  }
  choices.onchange=source.onchange=file.onchange=sync;sync()
  on('Konfirmasi unduhan',()=>{key('query',choices.value.split(':')[0]||model.value);go(39)})
  on('Uji kemampuan',async()=>{
   if(source.selectedIndex!==0||!choices.value)return say('Pilih model yang sudah terpasang di Ollama.')
   const r=await api.checkModel(choices.value)
   ;['chat','structured','tools'].forEach((k,j)=>title(tags[j],r[k].passed?'Lulus':'Gagal'))
   title(q('.line b',b),'Chat')
  })
  on('Simpan',async()=>{
   if(source.selectedIndex===2){if(!file.files.length)return say('Pilih berkas GGUF.');await api.importLocal(file.files[0]);go(42);return}
   if(source.selectedIndex!==0){key('cloudModel',model.value);go(33);return}
   if(!choices.value||!limit.reportValidity())return say('Pilih model Ollama dan batas konteks.')
   key('model',choices.value);await api.patchSettings({default_model:choices.value,context_limit:+limit.value});go(43)
  })
  return
 }
 if(i===33){
  const providers=await api.listCloudProviders(),[url,timeout,secret]=inputs,kind=selects[0]
  const name=field('Nama penyedia'),model=field('Model cloud',get('cloudModel'))
  const nameLabel=node('label','Nama penyedia');nameLabel.append(name)
  const modelLabel=node('label','Model ID');modelLabel.append(model)
  timeout.closest('label').after(nameLabel,modelLabel)
  Object.assign(timeout,{type:'number',min:1,max:120,required:true})
  secret.parentElement.firstChild.nodeValue='Kunci API'
  secret.value='';secret.type='password';secret.autocomplete='off'
  title(q('p',b),'Kunci disimpan di penyimpanan rahasia sistem. Jangan bagikan kunci API.')
  const preset=()=>{const j=kind.selectedIndex;url.value=j===0?settings.ollama_base_url:j===1?'http://localhost:4000/v1':'';[nameLabel,modelLabel,secret.parentElement].forEach(el=>el.hidden=j===0);secret.value=''}
  if(get('cloudModel'))kind.selectedIndex=2
  kind.onchange=preset;preset()
  on('● Aktif',()=>say('Penyensoran rahasia selalu aktif.'))
  const test=async fn=>{
   if(!timeout.reportValidity())return
   let id
   try{
    const r=await Promise.race([fn(),new Promise((_,reject)=>{id=setTimeout(()=>reject(Error('Batas waktu tercapai.')),Number(timeout.value)*1000)})])
    say(r.connected?'Terhubung':r.error||'Offline')
   }finally{clearTimeout(id)}
  }
  on('Uji koneksi',()=>{
   if(kind.selectedIndex===0)return test(()=>api.testOllamaConnection(url.value))
   const p=providers.find(t=>t.api_base===url.value&&t.default_model===model.value)
   return p?test(()=>api.testCloudProvider(p.id)):say('Simpan penyedia dahulu untuk menguji koneksi.')
  })
  on('Simpan',async()=>{
   if(kind.selectedIndex===0)return update({ollama_base_url:url.value})
   const slug=name.value.toLowerCase().trim().replace(/[^a-z0-9_-]+/g,'-')
   if(!url.value||!model.value||!secret.value||!slug)return say('Isi nama, endpoint, model, dan kunci API.')
   await api.createCloudProvider({name:slug,display_name:name.value,provider_type:'openai_compatible',api_base:url.value,default_model:model.value,api_key:secret.value,enabled:false})
   key('cloudModel',null);secret.value='';await render();say('Penyedia disimpan dalam keadaan nonaktif.')
  })
  for(const p of providers)b.append(line(p.display_name,p.default_model,btn('Uji',()=>test(()=>api.testCloudProvider(p.id))),btn(p.enabled?'Nonaktifkan':'Aktifkan',async()=>{await api.updateCloudProvider(p.id,{enabled:!p.enabled});await render()}),btn('Hapus',async()=>{if(confirm('Hapus penyedia '+p.display_name+'?')){await api.deleteCloudProvider(p.id);await render()}})))
  return
 }
 if(i===39){
  const query=inputs[0],grid=q('.grid',main),cards=all('.model',grid),d=await api.device()
  query.value=get('query');title(q('em',hero),'HUGGING FACE　 /　 GGUF')
  title(q('p',hero),gb(d.ram)+' RAM · '+gb(d.free_disk)+' tersedia')
  let results=JSON.parse(sessionStorage.getItem('studio.results')||'[]'),sort='Unduhan',filter='Semua',ticket=0
  const draw=()=>{
   const filtered=results.filter(t=>filter==='Semua'||(filter==='Publik'?!t.restricted:t.restricted))
   filtered.sort((a,b)=>sort==='Unduhan'?b.downloads-a.downloads:sort==='Nama'?a.repo.localeCompare(b.repo):String(b.updated).localeCompare(String(a.updated)))
   title(q('#result',main),filtered.length+' model · '+filter+' · '+sort)
   put(grid,...filtered.map((item,j)=>{
    const card=cards[j%cards.length].cloneNode(true)
    title(q('.tag',card),item.files.length+' berkas');title(q('h2',card),item.repo.split('/').at(-1))
    title(q('p',card),item.repo.split('/')[0]+' · '+(item.license||'Lisensi belum diketahui'))
    action(q('button',card),()=>{sessionStorage.setItem('studio.repo',JSON.stringify(item));sessionStorage.removeItem('studio.artifact');go(40)})
    return card
   }))
  }
  const search=async()=>{
   const seq=++ticket
   if(query.value.trim().length<2){title(q('#result',main),'Ketik sedikitnya dua karakter lalu tekan Enter.');return}
   title(q('#result',main),'Mencari…')
   try{
    const items=await api.searchCatalog(query.value)
    if(seq!==ticket)return
    key('query',query.value);results=items;sessionStorage.setItem('studio.results',JSON.stringify(items));draw()
   }catch(e){title(q('#result',main),e.message)}
  }
  query.onkeydown=e=>{if(e.key==='Enter')search()}
  const chooser=(label,items,select)=>on(label,()=>modal(label,...items.map(v=>btn(v,()=>{select(v);draw();q('dialog').close()}))))
  chooser('Filter',['Semua','Publik','Terbatas'],v=>filter=v)
  chooser('Urutkan ⌄',['Unduhan','Nama','Terbaru'],v=>sort=v)
  query.parentElement.after(btn('Cari',search,'cta'))
  draw()
  if(!results.length)title(q('#result',main),'Cari repositori GGUF di Hugging Face.')
  return
 }
 if([40,41,56].includes(i)){
  const repo=JSON.parse(sessionStorage.getItem('studio.repo')||'null')
  let artifact=JSON.parse(sessionStorage.getItem('studio.artifact')||'null')
  for(const el of all('.box, .fill, .chosen',main)){el.style.minWidth='0';el.style.overflowWrap='anywhere'}
  title(q('.chosen',main),repo?.repo||'Pilih model di katalog')
  const card=async()=>modal(repo.repo,node('pre',(await api.modelCard(repo.repo,repo.revision)).text))
  if(i===56){
   inputs[0].parentElement.firstChild.nodeValue='ID repositori'
   inputs[0].value=repo?.repo||'';inputs[1].value=repo?.revision||''
   inputs.forEach(el=>el.readOnly=true)
   title(q('small',a),artifact?.digest||'Belum diverifikasi')
   title(q('small',b),repo?.license||'Lisensi belum diketahui')
   title(q('.tag',b),repo?.restricted?'Terbatas':'—')
   b.append(repo?btn('Kartu model',card):link('Katalog',39));return
  }
  const d=await api.device()
  if(i===40){
   title(q('#desc',hero),repo?repo.files.length+' berkas · '+(repo.license||'—'):'Hugging Face')
   if(!repo)action(q('button',hero),()=>go(39))
   const labels=[repo?.revision||'—',repo?.license||'—','Belum diuji',settings.context_limit+' token',(await api.listModels()).connected?'Ollama':'Offline',settings.resource_mode+' · '+gb(d.ram),d.gpus.map(g=>gb(g.total*1048576)).join(' · ')||'—']
   all('.line small',main).forEach((el,j)=>title(el,labels[j]))
   if(repo)on('Lihat',card)
   return
  }
  const start=q('.cta',b)
  const display=()=>{
   for(const el of all('.qopt',a)){
    const selected=q('b',el.closest('.line')).textContent===artifact?.filename
    el.classList.toggle('on',selected);title(el,selected?'✓ Dipilih':'Pilih')
   }
   title(q('#variant',b),artifact?artifact.filename+' · '+gb(artifact.size):'Pilih berkas')
   title(all('small',b)[1],gb(d.free_disk));title(all('small',b)[2],repo?.repo||'—')
   title(q('p',b),artifact?'SHA-256 · '+artifact.digest:'Checksum diperiksa sebelum impor.')
   start.disabled=!!artifact&&artifact.size>d.free_disk
  }
  const anchor=q('hr',a);all('.line',a).forEach(el=>el.remove())
  inputs[0].value=data.storage;inputs[0].readOnly=true
  const list=group('variants')
  list.style.cssText='max-height:15.25em;overflow:auto;overscroll-behavior:contain'
  anchor.before(list)
  let version=0
  for(const file of repo?.files||[])list.append(line(file,file.match(/(?:^|[-.])((?:I?Q|F|BF)\d[\d_A-Z]*)\.gguf$/i)?.[1]?.toUpperCase()||'GGUF',btn('Pilih',async()=>{
   const id=++version
   const item=await api.inspectArtifact(repo.repo,repo.revision,file)
   if(id!==version||!main.isConnected)return
   artifact=item;sessionStorage.setItem('studio.artifact',JSON.stringify(item));display()
  },'qopt')))
  if(!repo?.files.length)anchor.before(link('Katalog',39))
  action(start,async()=>{
   if(!artifact)return repo?say('Pilih berkas terlebih dahulu.'):go(39)
   if(!confirm('Unduh '+artifact.filename+' ('+gb(artifact.size)+') dari '+repo.repo+'?'))return
   await api.download(artifact);go(42)
  });display();return
 }
 if(i===42||i===62){
  const refresh=async()=>{
   const jobs=await api.downloads()
   const actions=j=>{
    const operation=(label,op)=>btn(label,async()=>{
     if(op==='cancel'&&!confirm('Batalkan unduhan?'))return
     await (op==='resume'?api.download(j.artifact):api.transferAction(j.artifact.digest,op));await render()
    })
    if(['queued','downloading'].includes(j.status))return [operation('Jeda','pause'),operation('Batalkan','cancel')]
    if(['paused','failed'].includes(j.status))return [operation('Lanjutkan','resume'),operation('Batalkan','cancel')]
    return ['verified','local'].includes(j.status)?[operation('Impor','install')]:[]
   }
   const rows=jobs.map(j=>line(j.artifact.filename,j.status+' · '+gb(j.received)+' / '+gb(j.artifact.size),...actions(j)))
   if(i===42){
    const top=jobs.find(j=>['queued','downloading','paused','verified'].includes(j.status))||jobs.at(-1)
    const percent=top?Math.min(100,100*top.received/top.artifact.size):0
    title(q('em',hero),'ANTREAN LOKAL　 /　 '+(top?.status||'—'))
    title(q('h1',hero),top?.artifact.filename||'Belum ada unduhan')
    title(q('#progressText',hero),Math.floor(percent)+'% · '+gb(top?.received)+(top?.bytes_per_second?' · '+Math.round(top.bytes_per_second/1048576)+' MB/s':'')+(top?.error?' · '+top.error:''))
    q('#progress',hero).style.width=percent+'%'
    put(q('.row',hero),...(top?actions(top):[]),btn('Lihat model',()=>go(43),'cta'))
    put(a,group('row',node('h2','Antrean'),node('div','','fill'),btn('Segarkan',render)),...rows)
   }else{
    const [disk,access]=await Promise.all([api.device(),api.hubAccess()])
    const errors=jobs.filter(j=>j.error)
    put(a,...rows,
     line('Antrean lokal',jobs.length+' unduhan · '+jobs.filter(j=>j.status==='downloading').length+' berjalan'),
     line('Verifikasi berkas',errors[0]?.error||'SHA-256 diperiksa sebelum impor'),
     line('Akses Hugging Face',access.connected?'Token baca tersimpan':'Katalog publik',link('Hubungkan',46)),
     line('Ruang kosong',gb(disk.free_disk),link('Kelola',43)),
     line('Format yang didukung','Pilih GGUF yang kompatibel',link('Katalog',39)))
   }
   if(jobs.some(j=>['downloading','queued','verifying','importing'].includes(j.status)))setTimeout(()=>{if(main.isConnected)refresh().catch(ctx.fail)},1800)
  }
  await refresh();return
 }
 if(i===46){
  const access=await api.hubAccess(),token=inputs[0],choice=selects[0]
  token.value='';token.type='password';token.autocomplete='off'
  token.parentElement.firstChild.nodeValue='Token baca Hugging Face'
  token.placeholder=access.connected?'Tersimpan di keychain':'hf_…'
  choice.selectedIndex=access.connected?1:0
  const enabled=ctx.switchControl(ctx.find('● Aktif'),access.connected)
  on('Uji koneksi',async()=>{const r=await api.searchCatalog('Qwen');say('Katalog terhubung · '+r.length+' hasil')})
  on('Simpan',async()=>{
   if(choice.selectedIndex===0||!enabled()){
    if(access.connected&&confirm('Putuskan akses token dan kembali ke publik?'))await api.disconnectHub()
    else if(choice.selectedIndex>0)return say('Aktifkan akses baca.')
   }else if(token.value)await api.connectHub(token.value)
   else if(!access.connected)return say('Masukkan token baca.')
   token.value='';await render();say('Pengaturan akses diperbarui.')
  })
  return
 }
 if(i===55){
  const providers=await api.listCloudProviders()
  const current=providers.find(p=>p.enabled&&p.has_api_key)
  const details=all('small',a)
  title(details[0],current?.display_name||'Belum ada penyedia aktif')
  title(details[1],'Pesan, riwayat, memori grup dan instruksi agen')
  title(details[2],settings.allow_cloud_code?'Pola rahasia yang terdeteksi':'Blok kode berpagar, lampiran, pola rahasia')
  title(q('pre',b),'Izin diberikan saat mengirim pesan. Tidak ada permintaan tertunda.')
  on('Tetap lokal',()=>update({ai_mode:'local',allow_cloud_fallback:false}))
  const button=q('.cta',a)
  title(button,current?'Buka chat':'Hubungkan');action(button,()=>go(current?0:33));return
 }
 return workPage(ctx)
}
