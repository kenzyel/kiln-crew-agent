import {useState} from "react";
import {go,pages} from "./Studio";
import {useAppStore} from "../../stores/appStore";
import {apiClient} from "../../lib/apiClient";


export function SettingsPanel(){
  const settings=useAppStore(s=>s.settings);
  const [theme,setTheme]=useState(document.documentElement.dataset.theme??"Prism");
  const [density,setDensity]=useState(localStorage.getItem("kiln.density")??"Standar");
  const [mode,setMode]=useState("");
  const [notice,status]=useState("");
  const [saving,busy]=useState(false);
  async function save(){
    busy(true);
    try{
      if(mode==="cloud"||mode==="local"||mode==="hybrid"){
        const result=await apiClient.patchSettings({ai_mode:mode,...(mode==="local"?{allow_cloud_fallback:false}:{})});
        useAppStore.getState().setSettings(result);
        setMode("");
      }
      localStorage.setItem("kiln.theme",theme);
      localStorage.setItem("kiln.density",density);
      document.documentElement.dataset.theme=theme;
      document.documentElement.dataset.density=density;
      status("Pengaturan tersimpan.");
    }catch(e){status(String(e));}finally{busy(false);}
  }
  return <main className="form-fields">
    <div className="row"><h1>Pengaturan</h1><div className="fill"/></div>
    <div className="pair">
      <div className="box">
        <div className="row"><h2>Tampilan</h2><button onClick={()=>go(49)}>Tema & animasi</button><div className="fill"/></div>
        <label>Tema<select value={theme} onChange={e=>setTheme(e.target.value)}>
          <option value="Prism">Kiln Prism</option><option value="Lagoon">Lagoon</option><option>Sunset</option></select></label>
        <label>Kepadatan<select value={density} onChange={e=>setDensity(e.target.value)}>
          <option>Standar</option><option>Ringkas</option></select></label>
        <label>Penyedia default<select value={mode||settings?.ai_mode||"local"} onChange={e=>setMode(e.target.value)}>
          <option value="local">Ollama</option><option value="hybrid">Hybrid</option><option value="cloud">Cloud</option></select></label>
        <div className="line"><div className="fill"><b>Pintasan menu</b><br/><small>Ctrl + K</small></div></div>
        <div className="line"><div className="fill"><b>Kirim pesan</b><br/><small>Enter</small></div></div><hr/>
        <button className="cta" disabled={saving||!settings} onClick={()=>void save()}>Simpan</button>
        {notice&&<p role="status">{notice}</p>}
      </div>
      <div className="box"><div className="row"><h2>Sistem</h2><div className="fill"/></div>
        <div className="menu">{[11,34,35,36,38,25,10].map(id=><button key={id} className="group" onClick={()=>go(id)}>{pages[id].title}</button>)}</div>
      </div>
    </div>
    <div className="box"><slot name="advanced-settings"/></div>
  </main>;
}
