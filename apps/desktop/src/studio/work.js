export async function workPage(ctx){
 const {root,main,i,data,project,c,api,node,line,action,btn,go,get,key,q,all,modal,title,render,hero,link,say,a,b,put,on,group,panel,field,saveFile}=ctx
 const pid=project?.id
 const heading=q(':scope > .row',main)||node('h1',q('h1',main)?.textContent||'Kiln')
 const code=t=>{const pre=node('pre',t);pre.style.whiteSpace='pre-wrap';pre.style.overflowWrap='anywhere';return pre}
 if([3,18,19,20,59].includes(i)){
  const aside=q('aside',root)
  const side=q('article',root)
  if(side){
   const calls=project?.read_enabled?await api.listToolCalls({project_id:pid}):[]
   const budget=Math.min(c?.context_limit||32768,data.settings.context_limit),used=data.tokens||0
   const rows=all('.line',side)
   title(q('.tag',side),calls[0]?.workflow_id?.slice(0,8)||calls[0]?.status||'—')
   for(const call of calls.slice(0,4)){
    const agent=data.agents.find(x=>x.id===call.agent_id)
    const status=node('span',call.status,['completed','passed'].includes(call.status)?'tag green':'tag')
    rows[0].before(line(agent?.display_name||call.tool_name,agent?call.tool_name:new Date(call.created_at).toLocaleTimeString('id-ID'),status))
   }
   rows.forEach(el=>el.remove())
   q('.bar i',side).style.width=Math.min(100,used*100/budget)+'%'
   q('.bar + .row',side).firstChild.nodeValue=used.toLocaleString('id-ID')+' / '+budget.toLocaleString('id-ID')
   const [workflow,review]=all('button',side)
   action(workflow,()=>{key('run',calls.find(t=>t.workflow_id)?.workflow_id);go(4)})
   title(review,'Tinjau patch');action(review,()=>go(18));side.append(link('Git',59))
  }
  const menu=aside&&q('.menu',aside)
  if(aside){
   const projectButton=link('Proyek',2);projectButton.className='tag'
   put(aside,group('row',node('h2',project?.name||'Proyek'),node('div','','fill')),projectButton,node('hr'))
  }
  if(project&&!project.read_enabled){put(main,heading,panel('Akses proyek dibatasi',link('Ubah akses',27)));return}
  if(!pid){put(main,heading,panel('Belum ada proyek',link('Buka proyek',17)));return}
  if(aside){
   const rows=[]
   function tree(nodes){for(const file of nodes){
    if(file.kind==='dir'){rows.push(node('div','⌄　'+file.relative_path));tree(file.children||[])}
    else{
     const icon=file.name.endsWith('.css')?'#':file.name.endsWith('.json')?'{}':'◇'
     const entry=btn(icon+'　'+file.name,()=>{key('file.'+pid,file.relative_path);go(3)},'group')
     entry.setAttribute('aria-label',file.name);entry.title=file.relative_path
     entry.classList.toggle('on',get('file.'+pid)===file.relative_path)
     rows.push(entry)
    }
   }}
   tree(await api.getProjectFileTree(pid))
   aside.append(...rows,node('hr'),menu)
   on('Berkas',()=>modal(project.name,...rows.filter(el=>el.tagName==='BUTTON').map(el=>btn(el.title,()=>el.click()))))
  }
  if(i===3){
   const tabs=q(':scope > .row:nth-child(2)',main)
   const path=get('file.'+pid)
   if(!path){put(main,heading,tabs,node('hr'),node('p','Pilih berkas untuk membuka editor.'),link('Terminal',19));return}
   const file=await api.readProjectFile(pid,path),editor=node('textarea')
   editor.value=file.content;editor.setAttribute('aria-label',path);editor.spellcheck=false;editor.wrap='off'
   const container=q('#editor',main),pre=q('pre',container),gutter=node('span')
   container.removeAttribute('contenteditable')
   editor.style.cssText='flex:1;min-width:0;background:transparent;border:0;padding:0;margin:0;font:inherit;line-height:inherit;resize:none;white-space:pre;overflow:auto;tab-size:2'
   pre.style.cssText='display:flex;gap:1.5em;overflow:hidden'
   gutter.setAttribute('aria-hidden','true')
   gutter.style.cssText='white-space:pre;overflow:hidden;color:#abace0;user-select:none'
   let count=0
   editor.oninput=()=>{
    const lines=editor.value.split('\n').length
    if(lines===count)return
    count=lines
    const height=1.9*Math.min(22,Math.max(10,count))+'em'
    editor.style.height=gutter.style.height=height
    gutter.textContent=Array.from({length:lines},(_,j)=>String(j+1).padStart(2,'0')).join('\n')
   }
   editor.onscroll=()=>{gutter.scrollTop=editor.scrollTop}
   put(pre,gutter,editor);editor.oninput()
   title(q('.line small',main),path)
   on('Salin',()=>navigator.clipboard.writeText(editor.value))
   on('Usulkan patch',async()=>{
    await api.proposePatch(pid,{path,change_type:'modify',new_content:editor.value,expected_sha256:file.sha256});go(18)
   });return
  }
  if(i===19){
   const input=ctx.inputs[0];input.value='';input.placeholder='Perintah terminal'
   const calls=await api.listToolCalls({project_id:pid})
   title(q('pre',main),calls.map(call=>call.tool_name+' · '+call.status+'\n'+(call.error||JSON.stringify(call.output))).join('\n')||project.root_path)
   on('Tinjau perintah',async()=>{await api.proposeTerminalCommand(pid,input.value);go(29)});return
  }
  if(i===20){
   const list=await api.detectProjectTests(pid)
   title(q('em',hero),project.name);title(q('h1',hero),list.length+' penguji terdeteksi')
   const rerun=q('button',hero)
   if(!list.length)rerun.remove()
   else action(rerun,()=>q('.line button',main)?.click())
   put(main,heading,q(':scope > .row:nth-child(2)',main),node('hr'),hero,...list.map(t=>line(t.label,t.command,btn('Uji ulang',async()=>{if(confirm('Jalankan '+t.command+'?'))modal(t.label,code(JSON.stringify(await api.runProjectTests(pid,t.id),null,2)))}))),link('Buka tugas',4))
   const task=q(':scope > button:last-child',main)
   task.className='cta';task.before(node('hr'))
   if(!list.length)task.previousSibling.before(node('p','Tidak ada penguji terdeteksi.'));return
  }
  if(i===59){
   const status=await api.getGitStatus(pid),[message,destination]=ctx.inputs
   title(q('h2',a),project.name+' · '+(status.branch||'Git'))
   title(q('.line b',a),status.changed_files[0]?.path||project.name)
   title(q('.line small',a),status.is_git_repo?status.changed_files.length+' perubahan':'Bukan repositori Git')
   message.value='';destination.value='origin/'+(status.branch||'main')
   on('Diff',async()=>modal('Diff',code((await api.getGitDiff(pid)).diff||'Tidak ada perbedaan.')))
   on('Tinjau commit',async()=>{await api.proposeGitCheckpoint(pid,message.value);go(7)})
   on('Tinjau push',async()=>{await ctx.request('/api/v1/projects/'+pid+'/git/push/propose?destination='+encodeURIComponent(destination.value.trim()),{method:'POST'});go(7)})
   return
  }
 }
 if([7,18,29].includes(i)){
  const pending=await api.listApprovals({status:'pending',project_id:i===7?null:pid})
  const items=pending.filter(t=>i===7||(i===29?t.action_type==='terminal_exec':['file_write','file_delete'].includes(t.action_type)))
  const tabs=i===18?q(':scope > .row:nth-child(2)',main):null
  if(i===7){
   title(q('em',hero),items.length+' PERMINTAAN')
   title(q('h1',hero),items.length?'Perlu keputusanmu':'Tidak ada permintaan')
   put(a)
   if(!items.length)a.append(line('Persetujuan','Tidak ada tindakan yang menunggu.',link('Log audit',24)))
  }else if(i===18){
   put(main,heading,tabs,node('hr'))
   if(!items.length)main.append(panel('Tidak ada permintaan',link('Log audit',24)))
  }else if(!items.length){
   title(q('h2',a),project?.name||'Terminal');title(q('.tag',a),'—');title(q('pre',a),'Tidak ada perintah tertunda.')
   const details=all('small',a)
   title(details[0],project?.root_path||'Belum ada proyek');title(details[1],'Sesuai izin sistem operasi');title(details[2],'—')
   title(q('small',b),'Tidak ada izin aktif');title(all('small',b)[1],'Variabel sensitif disaring')
   const [terminal,audit]=all('button',b)
   title(terminal,'Terminal');terminal.classList.remove('danger');action(terminal,()=>go(19))
   title(audit,'Log audit');action(audit,()=>go(24))
  }
  for(const item of items){
   const decide=async yes=>{
    const result=yes?await api.approveToolAction(item.id):await api.rejectToolAction(item.id)
    await render()
    const call=result?.tool_call
    if(yes&&call&&['mcp_call','git_push','git_checkpoint','terminal_exec'].includes(call.tool_name))modal(call.status,code(call.error||call.output?.text||JSON.stringify(call.output,null,2)))
   }
   if(i===7){
    const isPatch=['file_write','file_delete'].includes(item.action_type)
    const review=()=>{key('project',item.project_id);go(isPatch?18:29)}
    if(isPatch||item.action_type==='terminal_exec')a.append(line(item.summary,item.risk_level,btn(isPatch?'Tinjau patch':'Tinjau',review,'cta')))
    else a.append(line(item.summary,item.risk_level),code(item.preview_text),group('row',btn('Tolak',()=>decide(false),'danger'),btn('Izinkan sekali',()=>decide(true),'cta')))
    continue
   }
   if(i===29&&items[0]===item){
    title(q('h2',a),project?.name||'Terminal');title(q('.tag',a),item.risk_level)
    title(q('pre',a),item.preview_text)
    const details=ctx.all('small',a)
    title(details[0],project?.root_path);title(details[1],'Sesuai izin sistem operasi');title(details[2],'60 detik')
    title(q('small',b),'Satu perintah lokal');title(ctx.all('small',b)[1],'Variabel sensitif disaring')
    on('Tolak',()=>decide(false));on('Izinkan sekali',()=>decide(true))
    continue
   }
   if(i===18&&['file_write','file_delete'].includes(item.action_type)){
    const diff=item.preview_text.split('\n')
    main.append(group('row',node('h2',item.summary),node('div','','fill'),node('span','+'+diff.filter(s=>/^\+[^+]/.test(s)).length+' −'+diff.filter(s=>/^-[^-]/.test(s)).length,'tag green')),code(item.preview_text),panel('Terapkan patch?',node('p',project.name+' · '+item.risk_level),group('row',btn('Tolak',()=>decide(false),'danger'),btn('Izinkan sekali',()=>decide(true),'cta'))))
    continue
   }
   main.append(panel(item.summary,code(item.preview_text),node('p',item.risk_level),btn('Tolak',()=>decide(false)),btn('Izinkan sekali',()=>decide(true),'cta')))
  }return
 }
 if([4,21,28,47,48,58,61].includes(i)){
  const runs=data.runs||[],selected=runs.find(r=>r.id===get('run'))||runs[0]
  const open=(r,page)=>{key('run',r.id);go(page)}
  if([48,58].includes(i)){
   const read=new Set(JSON.parse(get('readRuns')||'[]'))
   const mark=items=>{for(const item of items)read.add(item.id+item.status);key('readRuns',JSON.stringify([...read]));return render()}
   const notices=i===48?[...(await api.listApprovals({status:'pending'})).map(t=>({id:t.id,title:t.summary,status:t.status,page:7})),...(await api.downloads()).map(t=>({id:t.artifact.digest,title:t.artifact.filename,status:t.status,page:42})),...runs]:runs
   on('Tandai semua dibaca',()=>mark(notices))
   const list=group('box')
   for(const run of notices){
    const entry=line(run.title,run.status,btn(i===48?'Buka':run.final_report_message_id?'Laporan':'Detail',()=>run.page?go(run.page):open(run,run.final_report_message_id?28:21)),...(i===48&&!read.has(run.id+run.status)?[btn('✓',()=>mark([run]))]:[]))
    list.append(i===48?group('notice',entry):entry)
   }
   if(!notices.length)list.append(node('p','Belum ada proses.'));put(main,heading,list);return
  }
  if(i===47){
   const team=data.agents.filter(agent=>c?.member_ids?.includes(agent.id))
   team.sort((x,y)=>Number(y.id===c?.default_agent_id)-Number(x.id===c?.default_agent_id))
   const graph=q('svg.graph',a)
   const svg=(tag,attrs,text='')=>{
    const el=document.createElementNS('http://www.w3.org/2000/svg',tag)
    for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v)
    el.textContent=text;graph.append(el);return el
   }
   graph.replaceChildren()
   const height=Math.max(310,(team.length-1)*72)
   graph.setAttribute('viewBox','0 0 800 '+height)
   title(q('h2',a),c?.title||'Grup');title(q('.tag',a),team.length+' agen')
   team.forEach((agent,j)=>{
    const x=j?500:110,y=j?(j-.5)*height/(team.length-1):height/2
    if(j)svg('path',{d:'M138 '+height/2+' C300 '+height/2+' 280 '+y+' 472 '+y,stroke:'#73f6df',fill:'none','stroke-width':2,'stroke-dasharray':'9 8',class:'stream'})
    svg('circle',{cx:x,cy:y,r:27,fill:j?'#2b3154':'#6545db',stroke:'#a995ff'})
    svg('text',{x,y:y+6,fill:'white','text-anchor':'middle'},agent.avatar_key.slice(0,3))
    svg('text',{x:x+36,y:y+6,fill:'white'},agent.display_name)
   })
   if(!team.length)svg('text',{x:70,y:145,fill:'white'},'Pilih grup untuk melihat anggota.')
   action(q('[data-prism-click^="flowPause"]',a),el=>{el.textContent=q('.network',a).classList.toggle('still')?'Putar aliran':'Jeda aliran'})
   put(main,heading,a,...runs.filter(r=>r.conversation_id===c?.id).map(r=>line(r.title,r.status,btn('Detail',()=>open(r,21)))),line(c?.title||'Percakapan',c?.last_message,link('Chat',0)),line('Persetujuan','Perubahan berkas',link('Tinjau',18)))
   return
  }
  const run=selected?await api.getWorkflow(selected.id):null
  const tasks=run?.tasks||[],thread=threadsForRun(),task=tasks.find(t=>t.id===get('task'))||tasks[0]
  function threadsForRun(){return ctx.threads.find(t=>t.id===run?.conversation_id)}
  const openTask=t=>{key('task',t.id);open(run,21)}
  const change=async fn=>{await fn(run.id);await render()}
  const controls=group('row',btn('Segarkan',render))
  if(run?.status==='running')controls.append(btn('Jeda',()=>change(api.pauseWorkflow)))
  if(run?.status==='paused')controls.append(btn('Lanjutkan',()=>change(api.resumeWorkflow)))
  if(['running','paused','planning'].includes(run?.status))controls.append(btn('Batalkan',()=>change(api.cancelWorkflow)))
  if(hero){
   title(q('em',hero),run?run.id.slice(0,8)+' / '+thread?.title:'ALUR KERJA')
   title(q('h1',hero),run?.title||'Belum ada proses')
  }
  if(i===4){
   controls.prepend(node('span',run?.status||'—','tag'))
   controls.append(btn(run?'Tinjau':'Percakapan',()=>go(run?7:0),'cta'))
   q('.row',hero).replaceWith(controls)
   put(a,node('h2','Dependensi'),...tasks.map((t,j)=>line(String(j+1).padStart(2,'0')+'　'+t.title,t.assigned_agent_name||t.description,btn(t.status,()=>openTask(t)))))
   if(!tasks.length)a.append(line('Mulai proses','Ketik @all di percakapan grup.'))
   title(q('pre',b),run?.error||run?.agent_messages.map(m=>[new Date(m.created_at).toLocaleTimeString(),m.sender_agent_name,m.message_type].join(' · ')).join('\n')||'—')
   return
  }
  if(i===21){
   title(q('h1',hero),task?.title||run?.title||'Belum ada tugas')
   const dataRows=[task?.depends_on_task_ids.map(id=>tasks.find(t=>t.id===id)?.title).join(', '),task?.acceptance_criteria.join(' · '),thread?.policy.models[task?.assigned_agent_id]||thread?.default_model_name||ctx.settings.default_model,task?.output_summary]
   ctx.all('small',a).forEach((el,j)=>title(el,dataRows[j]||'—'))
   title(q('pre',b),[task?.error||run?.error||task?.description||'—','Percobaan ulang '+(task?.retry_count??0)+' / '+(task?.retry_limit??0),'Status '+(task?.status||'—')].join('\n'))
   if(task?.status==='failed')controls.prepend(btn('Coba lagi',async()=>{await api.retryTask(run.id,task.id);go(4)}))
   ctx.all('.row',b).at(-1).replaceWith(controls)
   on('Lihat',()=>task?.output_artifact?modal(task.title,code(JSON.stringify(task.output_artifact,null,2))):go(3))
   return
  }
  if(i===28){
   const messages=run?await api.listMessages(run.conversation_id):[]
   title(q('p',hero),messages.find(m=>m.id===run?.final_report_message_id)?.content||'Belum ada laporan.')
   put(a,node('h2','Hasil'),...tasks.map(t=>line(t.title,t.status,btn('Pratinjau',()=>modal(t.title,code(t.output_summary||t.error||t.description))))))
   const duration=run?.finished_at?Math.round((Date.parse(run.finished_at)-Date.parse(run.started_at))/1000)+' detik':'—'
   put(b,node('h2','Ringkasan'),line('Tugas',String(tasks.length)),line('Durasi',duration),line('Langkah',run?run.current_step+' / '+run.max_steps:'—'))
   return
  }
  if(i===61){
   const samples=ctx.all('.line',a)
   put(a)
   tasks.forEach((t,j)=>{
    const row=samples[j%samples.length].cloneNode(true)
    title(q('b',row),t.assigned_agent_name||'Agen');title(q('small',row),t.title+' · '+t.status)
    if(t.status!=='running')q('.dots',row)?.remove()
    action(q('button',row),()=>openTask(t));a.append(row)
   })
   if(!tasks.length)a.append(line('Belum ada tugas','Ketik @all di percakapan grup.',link('Chat',0)))
   title(q(':scope > .tag',main),run?.status||'—');main.append(controls);return
  }
 }
 if(i===24){
  const rows=(await api.listToolCalls()).map(({id,status,tool_name,created_at})=>({id,status,tool_name,created_at}))
  const events=[...rows,...data.runs.map(({id,status,created_at})=>({id,status,created_at,tool_name:'workflow'}))]
  events.sort((x,y)=>y.created_at.localeCompare(x.created_at))
  const search=ctx.inputs[0]
  const visible=()=>events.filter(r=>[r.tool_name,r.status,r.created_at,r.id].join(' ').toLowerCase().includes(search.value.trim().toLowerCase()))
  const draw=()=>{
   const items=visible()
   put(a,...items.map(r=>group('item',line(new Date(r.created_at).toLocaleTimeString('id-ID',{hour:'2-digit',minute:'2-digit'})+'　'+r.tool_name,r.id,node('span',r.status,'tag')))))
   if(!items.length)a.append(node('p',search.value?'Tidak ada hasil.':'Belum ada aktivitas.'))
  }
  search.oninput=draw;draw()
  const download=ctx.buttons.at(-1)
  title(download,'Ekspor log');action(download,()=>saveFile('kiln-audit.json',visible()))
  return
 }
 if(i===60){
  const file=field('Berkas teks','','file')
  const names=data.messages.filter(m=>m.content.includes('[Lampiran Kiln]'))
  title(q('.line b',a),c?.title||'Grup');title(q('.line small',a),names.length+' lampiran dalam transkrip')
  title(ctx.all('small',a)[1],'Riwayat proses grup')
  title(ctx.all('small',a)[2],'Berkas teks maksimal 100 KB')
  file.hidden=true;a.append(file)
  on('Pilih',()=>file.click())
  file.onchange=async()=>{try{
   const f=file.files[0];if(!f||f.size>100000)return say('Pilih berkas teks maksimal 100 KB.')
   if(!c?.policy.read_files)return say('Pilih grup dengan izin baca berkas.');ctx.attach(c.id,await f.text(),f.name);go(0)
  }catch(e){ctx.fail(e)}};return
 }
 if(i===64){
  on('Menu grup',()=>ctx.groupMenu(c))
  on('Menu model',async()=>{
   const models=await ctx.models()
   modal('Model lokal',...models.map(([id,name])=>line(name,'Ollama',btn('Uji',()=>{key('model',id);go(44)}),btn('Benchmark',()=>{key('model',id);go(23)}))),link('Model saya',43))
  })
 }

}
