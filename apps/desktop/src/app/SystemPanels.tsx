
import { go } from "./prism/Studio";
import { useEffect, useState } from "react";
import { apiClient } from "../lib/apiClient";


const gb = (n: number | null) =>
  n == null ? "tidak tersedia" : (n / 2 ** 30).toFixed(1) + " GiB";

export function Device() {
  const [data, setData] =
    useState<Awaited<ReturnType<typeof apiClient.device>>>();
  const [paused, setPaused] = useState(false);
  const [history, setHistory] = useState<number[]>([]);
  const [stamp, setStamp] = useState("");
  const [error, setError] = useState(false);
  useEffect(() => {
    if (paused) return;
    let stopped = false;
    let timer: number;
    async function tick() {
      try {
        const current = await apiClient.device();
        if (!stopped) {
          setData(current);
          if (current.cpu_percent != null)
            setHistory((h) => [...h.slice(-47), current.cpu_percent!]);
          setStamp(new Date().toLocaleTimeString());
          setError(false);
        }
      } catch {
        if (!stopped) setError(true);
      }
      if (!stopped) timer = window.setTimeout(tick, 5000);
    }
    void tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [paused]);
  const gpu = data?.gpus[0];
  const ram =
    data?.ram && data.available != null
      ? Math.round(100 * (1 - data.available / data.ram))
      : null;
  return (
    <>
      {error && <p role="alert">Data gagal diperbarui.</p>}
      <div className="grid">
        {(
          [
            ["CPU", data?.cpu_percent],
            ["GPU", gpu?.percent],
            ["RAM", ram],
          ] as const
        ).map(([label, value]) => (
          <div className="box" key={label}>
            <em>{label}</em>
            <h1>{value == null ? "—" : value + "%"}</h1>
            <div className="bar">
              <i style={{ width: (value ?? 0) + "%" }} />
            </div>
          </div>
        ))}
      </div>
      <div className="box">
        <div className="row">
          <h2>Beban perangkat</h2>
          <div className="fill" />
          <small>{stamp}</small>
          <button onClick={() => setPaused(!paused)}>
            {paused ? "Lanjutkan pemantauan" : "Jeda pemantauan"}
          </button>
        </div>
        <div
          style={{ display: "flex", alignItems: "end", gap: 4, height: 100 }}
          aria-label="Riwayat CPU"
        >
          {history.map((value, i) => (
            <i
              key={i}
              title={value + "%"}
              style={{
                flex: 1,
                maxWidth: 24,
                height: Math.max(1, value) + "%",
                background: "linear-gradient(#61eaca,#6746f9)",
                borderRadius: 4,
              }}
            />
          ))}
        </div>
        {data && (
          <>
            <p>
              {data.os} · {data.cpu} · {data.threads} thread
            </p>
            <p>
              RAM tersedia {gb(data.available)} dari {gb(data.ram)}
            </p>
            <div className="line">
              <div className="fill">
                <b>VRAM</b>
                <br />
                {data.gpus.length
                  ? data.gpus.map((g) => (
                      <small key={g.name}>
                        {g.name} · {g.total - g.free} / {g.total} MiB{" "}
                      </small>
                    ))
                  : "Data GPU NVIDIA tidak tersedia."}
              </div>
              <button onClick={() => go(34)}>Profil</button>
            </div>
            <div className="line">
              <div className="fill">Ruang disk kosong {gb(data.free_disk)}</div>
              <button onClick={() => go(6)}>Analitik</button>
            </div>
          </>
        )}
      </div>
    </>
  );
}

export function Backup() {
  const [data, setData] =
    useState<Awaited<ReturnType<typeof apiClient.backups>>>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function refresh(action?: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      if (action) await action();
      setData(await apiClient.backups());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Cadangan gagal");
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void refresh();
  }, []);
  return (
    <div>
      <h2>Cadangan lokal</h2>
      <p>
        Salinan SQLite lokal menyimpan riwayat, proyek dan konfigurasi. Berkas
        proyek, bobot model dan kunci di Credential Manager disimpan terpisah.
      </p>
      <button disabled={busy} onClick={() => refresh(apiClient.backup)}>
        Buat cadangan
      </button>
      <button disabled={busy} onClick={() => refresh()}>
        Segarkan
      </button>
      {error && <p role="alert">{error}</p>}
      {data?.state === "pending" && (
        <p role="status">
          Pemulihan dijadwalkan saat aplikasi dibuka kembali.
          <button
            disabled={busy}
            onClick={() => refresh(apiClient.cancelRestore)}
          >
            Batalkan pemulihan
          </button>
        </p>
      )}
      {data?.state === "failed" && (
        <p role="alert">Pemulihan gagal. Periksa integritas cadangan.</p>
      )}
      {data?.state === "restored" && <p>Pemulihan terakhir berhasil.</p>}
      {data?.items.map((item) => (
        <p key={item.id}>
          {item.id} · {item.size.toLocaleString()} byte
          <button
            disabled={busy || data.state === "pending"}
            onClick={() => {
              if (
                window.confirm(
                  "Ganti database saat startup berikutnya dengan " +
                    item.id +
                    "? Kiln akan mencadangkan kondisi saat ini terlebih dahulu.",
                )
              ) {
                void refresh(() => apiClient.restore(item.id));
              }
            }}
          >
            Pulihkan
          </button>
        </p>
      ))}
    </div>
  );
}
