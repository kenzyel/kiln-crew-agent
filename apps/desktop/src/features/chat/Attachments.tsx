import {useRouteNumber} from "../../app/prism/Studio";
import { useEffect,useRef,useState } from "react";
import { Modal } from "../../components/Modal";

interface Props {
  destination: string;
  prompt: string;
  onChange: (text: string) => void;
}

export function Attachments({ destination, prompt, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const page=useRouteNumber();
  useEffect(()=>setOpen(page===60),[page]);
  const [file, setFile] = useState<File>();
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState("");
  const [reading, setReading] = useState(false);
  function close() {
    if(input.current) input.current.value="";
    setOpen(false);
    setError("");
    setFile(undefined);
  }
  async function attach() {
    if (!file || reading) return;
    if (file.size > 48000 || !/^[\p{L}\p{N} _.-]+\.(txt|md|csv|json|py|ts|tsx|js|css|rs)$/iu.test(file.name)) {
      setError("Pilih berkas teks hingga 48.000 byte dengan ekstensi yang didukung.");
      return;
    }
    setReading(true);
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
      if (text.includes("\0") || /-----BEGIN .*PRIVATE KEY-----|\b(?:sk-|hf_)[\w-]{16,}|(?:password|api[_-]?key|secret|token)\s*[:=]\s*\S+/i.test(text)) {
        setError("Berkas mengandung data biner atau kemungkinan kredensial. Hapus data sensitif dahulu.");
        return;
      }
      const quoted = text.split(/\r?\n/).map((line) => "> " + line).join("\n");
      const next = prompt + "\n\nLampiran " + file.name + "\n" + quoted;
      if (next.length > 64000) {
        setError("Pesan dan lampiran melebihi 64.000 karakter.");
        return;
      }
      onChange(next);
      close();
    } catch {
      setError("Berkas tidak dapat dibaca sebagai teks UTF-8.");
    } finally { setReading(false); }
  }
  const contents=(      <div className="space-y-4">
        <p>Tujuan · {destination}</p>
        <p>Teks akan masuk ke draf. Tinjau atau hapus isinya sebelum mengirim.</p>
        <input ref={input} aria-label="Berkas teks lokal" type="file" disabled={reading}
          accept=".txt,.md,.csv,.json,.py,.ts,.tsx,.js,.css,.rs"
          onChange={(e) => { setFile(e.target.files?.[0]); setError(""); }} />
        {file && <p>{file.name} · {file.size.toLocaleString()} byte · perangkat lokal</p>}
        {error && <p role="alert">{error}</p>}
        <button type="button" disabled={reading || (page===60 && !file)} onClick={close}>Lepaskan</button>
        <button type="button" disabled={!file || reading} onClick={attach}
          className="prism-active ml-3 rounded-lg p-2">Masukkan ke draf</button>
      </div>
);
  if(page===60)return contents;
  return <>
    <button type="button" aria-label="Pusat lampiran" className="rounded-lg border px-3 py-2"
      onClick={() => setOpen(true)}>+</button>
    <Modal title="Pusat lampiran" open={open} onClose={() => { if (!reading) close(); }}>
      {contents}
    </Modal>
  </>;
}
