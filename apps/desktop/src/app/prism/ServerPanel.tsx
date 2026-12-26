import {useEffect,useState} from "react";
import {apiClient,type LocalServer} from "../../lib/apiClient";
import {useAppStore} from "../../stores/appStore";
import {go,Wave} from "./Studio";

const empty:LocalServer={name:"",endpoint:"",root:"",group_id:null,read:true,write:false,enabled:true};
export function ServerPanel({page}:{page:8|37}){
  const [servers,setServers]=useState<LocalServer[]>([]);
  const [server,set]=useState(empty);
  const [busy,setBusy]=useState(true);
  const [status,notice]=useState("");
  const [groups,setGroups]=useState(useAppStore.getState().conversations);
  const models=useAppStore(s=>s.modelsState);
  const mode=useAppStore(s=>s.settings?.ai_mode);
  useEffect(()=>{
    let live=true;
    Promise.all([apiClient.servers(),apiClient.listConversations()]).then(([list,items])=>{
      if (!live)return;
      setGroups(items);
      setServers(list);
      set(list.find(s=>s.id===sessionStorage.getItem("kiln.server"))??empty);
    }).catch(e=>notice(String(e))).finally(()=>setBusy(false));
    return ()=>{live=false;};
  },[]);
  function edit(id=""){
    sessionStorage.setItem("kiln.server",id);
    go(37);
  }
  async function run(action:"save"|"test"|"remove"){
    if(busy)return;
    setBusy(true);notice("");
    try {
      if(action==="test"){
        const result=await apiClient.testServer(server);
        notice("Terhubung · "+result.name+" · "+result.ms+" ms");
        return;
      }
      if(action==="remove" && server.id){
        if(!confirm("Hapus koneksi "+server.name+" dari Kiln?"))return;
        await apiClient.deleteServer(server.id);
      } else await apiClient.saveServer(server);
      sessionStorage.removeItem("kiln.server");
      go(8);
    }catch(e){notice(String(e));}finally{setBusy(false);}
  }
  const toggle=(key:"enabled"|"read"|"write",label:string)=>(
    <div className="line"><div className="fill"><b>{label}</b>{key==="write"&&<small> · Minta izin</small>}</div>
      <button type="button" className="plain" aria-label={label} aria-pressed={server[key]}
        onClick={()=>set({...server,[key]:!server[key]})}>{server[key]?"● Aktif":"○ Nonaktif"}</button></div>);
  return <main className="form-fields">
    <div className="row"><h1>{page===8?"Integrasi":"Detail integrasi"}</h1><div className="fill"/>
      {page===37&&<button onClick={()=>go(8)}>Integrasi</button>}</div>
    {status&&<p role="status">{status}</p>}
    {page===8?<><div className="hero"><Wave/><em>FASE 8　 /　 MCP LOKAL</em><h1>Hubungkan alat tim</h1>
      <button className="cta" onClick={()=>edit()}>＋ Tambah server MCP</button></div>
      <div className="box">{servers.map(s=><div key={s.id} className="line">
        <div className="fill"><b>{s.name}</b><br/><small>{s.endpoint}</small></div>
        <span className="tag">{s.enabled?"● Aktif":"○ Nonaktif"}</span>
        <button onClick={()=>edit(s.id)}>Kelola</button></div>)}
        {!servers.length&&!busy&&<p>Belum ada server MCP.</p>}
      </div>
      <div className="box"><h2>Penyiapan awal</h2>
        <div className="line"><div className="fill"><b>{models?.connected?"Terhubung":"Offline"} · Ollama</b><br/><small>Mode AI · {mode}</small></div>
        <button onClick={()=>go(5)}>Model & penyedia</button><button onClick={()=>go(33)}>Kelola koneksi</button></div>
      </div></>:<form className="pair" onSubmit={e=>{e.preventDefault();void run("save");}}>
        <div className="box"><h2>Server MCP</h2>
        <label>Nama<input disabled={busy} required value={server.name} onChange={e=>set({...server,name:e.target.value})}/></label>
        <label>Endpoint<input disabled={busy} type="url" placeholder="http://localhost:8080/mcp" required value={server.endpoint} onChange={e=>set({...server,endpoint:e.target.value})}/></label>
        <label>Grup<select value={server.group_id??""} onChange={e=>set({...server,group_id:e.target.value||null})}>
          <option value="">Tanpa grup</option>{groups.filter(g=>g.member_ids).map(g=><option key={g.id} value={g.id}>{g.title}</option>)}</select></label>
        <button type="button" disabled={busy||!server.endpoint||!server.name} onClick={()=>void run("test")}>Uji koneksi</button></div>
        <div className="box"><h2>Cakupan akses</h2>
        <label>Root<input value={server.root} onChange={e=>set({...server,root:e.target.value})}/></label>
        {toggle("enabled","Koneksi")}{toggle("read","Baca")}{toggle("write","Tulis")}
        <small>Uji koneksi hanya mengirim inisialisasi MCP. Eksekusi alat eksternal belum tersedia.</small><hr/>
        <button disabled={busy} className="cta" type="submit">Simpan</button>
        {server.id&&<button disabled={busy} type="button" onClick={()=>void run("remove")}>Hapus</button>}
        </div></form>}
  </main>;
}
