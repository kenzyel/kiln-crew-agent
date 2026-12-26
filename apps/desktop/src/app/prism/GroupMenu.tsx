import { useRef, useState } from "react";
import { createPortal } from "react-dom";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import type { Conversation } from "../../types/api";
import { Modal } from "../../components/Modal";
import { go } from "./Studio";

function without<T>(map: Record<string,T>, id: string) {
  const copy = {...map};
  delete copy[id];
  return copy;
}

export function GroupMenu({group, info}: {group: Conversation; info?:()=>void}) {
  const trigger = useRef<HTMLButtonElement>(null);
  const [position,setPosition] = useState<{left:number;top:number}|null>(null);
  const [confirming,setConfirming] = useState(false);
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const id = group.id;
  function close() {
    setPosition(null);
    trigger.current?.focus();
  }
  async function change(kind:"pin"|"archive"|"delete") {
    if (busy) return;
    close();
    setBusy(true);
    try {
      const saved = kind==="delete"
        ? await apiClient.deleteConversation(id,group.updated_at)
        : await apiClient.updateConversation(id,{
            expected_updated_at:group.updated_at,
            ...(kind==="pin"?{pinned:!group.pinned}:{archived:!group.archived})
          });
      const s=useAppStore.getState();
      const list=saved?s.conversations.map(c=>c.id===id?saved:c):s.conversations.filter(c=>c.id!==id);
      s.setConversations(list);
      if (!saved) {
        useAppStore.setState({
          messagesByConversation:without(s.messagesByConversation,id),
          draftsByConversation:without(s.draftsByConversation,id),
          modelByConversation:without(s.modelByConversation,id),
          usageByConversation:without(s.usageByConversation,id),
          activeWorkflowIdByConversation:without(s.activeWorkflowIdByConversation,id),
          workflowsById:Object.fromEntries(Object.entries(s.workflowsById).filter(([,w])=>w.conversation_id!==id))
        });
      }
      if (s.selectedConversationId===id && (!saved || saved.archived)) {
        s.setSelectedConversationId(list.find(c=>!c.archived && (!s.selectedProjectId || c.project_id===s.selectedProjectId))?.id??null);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally { setBusy(false); setConfirming(false); }
  }
  return <>
    <button type="button" ref={trigger} aria-label={"Menu grup "+group.title} title="Opsi grup"
      aria-haspopup="menu" aria-expanded={!!position} disabled={busy}
      style={{minWidth:30,padding:"4px",fontSize:20,lineHeight:1.2}}
      onClick={e=>{
        const rect=e.currentTarget.getBoundingClientRect();
        setPosition({left:Math.max(6,Math.min(innerWidth-222,rect.right-210)),top:Math.max(6,Math.min(innerHeight-218,rect.bottom+4))});
      }}>⋯</button>
    {position && createPortal(<div style={{position:"fixed",inset:0,zIndex:100}} onClick={close}
      onKeyDown={e=>{if(e.key==="Escape"){e.stopPropagation();close();}}}>
      <div className="kiln-group-menu" role="menu" aria-label={group.title} style={position}
        onBlur={e=>{if(e.relatedTarget && !e.currentTarget.contains(e.relatedTarget))setPosition(null);}}>
        <button role="menuitem" autoFocus onClick={()=>{
          if(info) info();
          else {
            const s=useAppStore.getState();
            s.setSelectedProjectId(group.project_id);s.setSelectedConversationId(id);go(13);
          }
        }}>Info grup</button>
        <button role="menuitem" onClick={()=>void change("pin")}>{group.pinned?"Lepas sematan":"Sematkan"}</button>
        <button role="menuitem" onClick={()=>void change("archive")}>{group.archived?"Pulihkan":"Arsipkan"}</button>
        <button role="menuitem" style={{color:"#ff9baa"}} onClick={()=>setConfirming(true)}>Hapus grup</button>
      </div>
    </div>,document.body)}
    <Modal open={confirming} title="Hapus grup?" onClose={()=>{if(!busy)setConfirming(false)}}>
      <p>Grup <b>{group.title}</b>, pesan, dan riwayat prosesnya akan dihapus permanen. Berkas proyek tetap tersimpan.</p>
      <div className="mt-4 flex justify-end gap-4">
        <button disabled={busy} onClick={()=>setConfirming(false)}>Batal</button>
        <button disabled={busy} className="rounded-lg bg-red-700 px-4 py-2 text-white" onClick={()=>void change("delete")}>Hapus permanen</button>
      </div>
    </Modal>
    <Modal open={!!error} title="Perubahan grup gagal" onClose={()=>setError("")}><p role="alert">{error}</p></Modal>
  </>;
}
