import { useEffect, useState } from "react";
import { useAppStore } from "../stores/appStore";
import { Backup } from "./SystemPanels";
import { apiClient } from "../lib/apiClient";

export function applyPreferences() {
  document.documentElement.dataset.density=window.localStorage?.getItem("kiln.density")||"Standar";
  document.documentElement.dataset.theme = window.localStorage?.getItem("kiln.theme") || "Prism";
  document.documentElement.dataset.motion = window.localStorage?.getItem("kiln.motion") || "system";
}

export function Personalization() {
  const models = useAppStore((s) => s.modelsState);
  const streams = useAppStore((s) => s.activeStreamsByConversation);
  const [size, setSize] = useState(() => [window.innerWidth, window.innerHeight]);
  useEffect(() => {
    const measure = () => setSize([window.innerWidth, window.innerHeight]);
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, []);
  const [version, setVersion] = useState("");
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  const [motion, setMotion] = useState(document.documentElement.dataset.motion);
  useEffect(() => {
    apiClient.getHealth().then((r) => setVersion(r.version)).catch(() => setVersion("offline"));
  }, []);
  return <section className="kiln-monitor mx-auto max-w-3xl space-y-4 p-6">
    <h1 className="text-xl font-semibold">Personalisasi</h1>
    <article>
      <h2>Tema</h2>
      {["Prism", "Lagoon", "Sunset"].map((label) => <button key={label} aria-pressed={theme === label}
        onClick={() => {
          window.localStorage?.setItem("kiln.theme", label);
          setTheme(label);
          applyPreferences();
        }}>{label}</button>)}
      <label className="mt-4 block"><input type="checkbox" checked={motion === "reduce"}
        onChange={(event) => {
          const next = event.target.checked ? "reduce" : "system";
          window.localStorage?.setItem("kiln.motion", next);
          setMotion(next);
          applyPreferences();
        }} /> Kurangi animasi</label>
    </article>
    <article>
      <h2>Sistem desain</h2>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        {["bg-canvas", "bg-surface", "bg-elevated", "accent-ember", "status-ok", "status-error"].map((token) =>
          <div key={token}><div className="h-10 rounded-lg border" style={{background: "var(--" + token + ")"}} />
            <code>{token}</code></div>)}
      </div>
    </article>
    <article>
      <h2>Status antarmuka</h2>
      <p>Area tampilan {size.join(" x ")} px / {size[0] < 1000 ? "Navigasi ringkas" : "Navigasi desktop"}</p>
      <p>Backend {version || "Memeriksa"} / Ollama {models ? (models.connected ? "Terhubung" : "Offline") : "Memeriksa"}</p>
      <p>Streaming aktif {Object.values(streams).filter(Boolean).length}</p>
      <p>Tema {theme} / Animasi {motion === "reduce" ? "Dikurangi" : "Sesuai sistem"}</p>
      <button onClick={() => {
        const data = JSON.stringify({version, viewport: size, theme, motion, ollama: models?.connected,
          streams: Object.values(streams).filter(Boolean).length}, null, 2);
        const url = URL.createObjectURL(new Blob([data], { type: "application/json" }));
        const link = document.createElement("a");
        link.href = url;
        link.download = "kiln-diagnostics.json";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 5000);
      }}>Unduh diagnostik tanpa isi pesan</button>
    </article>
    <Backup />
    <article>
      <h2>Pintasan</h2>
      <p>Ctrl / Cmd + K · Cari halaman dan percakapan</p>
      <p>↑ ↓ · Pilih hasil atau mention</p>
      <p>Enter · Kirim pesan atau pilih hasil</p>
      <p>Shift + Enter · Baris baru</p>
      <p>Esc · Tutup dialog</p>
    </article>
    <article>
      <h2>Tentang Kiln</h2>
      <p>Kiln Crew Agent · Backend {version || "…"}</p>
      <p>Windows · Tauri · React · FastAPI · SQLite</p>
    </article>
  </section>;
}
