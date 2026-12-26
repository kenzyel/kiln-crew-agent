import { useEffect, useState } from "react";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import type { AppSettings, CloudProvider } from "../../types/api";
import { Backup } from "../SystemPanels";
import { Wave, go, pages } from "./Studio";

function Jump({ to, label }: { to: number; label?: string }) {
  return (
    <button type="button" onClick={() => go(to)}>
      {label ?? pages[to].title}
    </button>
  );
}
function Row({
  name,
  value,
  to,
  label,
}: {
  name: string;
  value: string;
  to?: number;
  label?: string;
}) {
  return (
    <div className="line">
      <div className="fill">
        <b>{name}</b>
        <br />
        <small>{value}</small>
      </div>
      {to !== undefined && <Jump to={to} label={label} />}
    </div>
  );
}
export function ProviderPanels({ page }: { page: number }) {
  const settings = useAppStore((s) => s.settings);
  const models = useAppStore((s) => s.modelsState);
  const streams = useAppStore((s) => s.activeStreamsByConversation);
  const [providers, setProviders] = useState<CloudProvider[]>([]);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [mode, setMode] =
    useState<NonNullable<AppSettings["ai_mode"]>>("local");
  const [fallback, setFallback] = useState(false);
  const [model, setModel] = useState("");
  const [budget, setBudget] = useState("");
  useEffect(() => {
    if (!settings) return;
    setMode(settings.ai_mode ?? "local");
    setFallback(!!settings.allow_cloud_fallback);
    setModel(settings.default_model ?? "");
    setBudget(String(settings.monthly_budget_usd ?? ""));
  }, [settings]);
  useEffect(() => {
    let live = true;
    if (page !== 35)
      apiClient
        .listCloudProviders()
        .then((p) => {
          if (live) setProviders(p);
        })
        .catch((e) => {
          if (live) setNotice(String(e));
        });
    return () => {
      live = false;
    };
  }, [page]);
  const provider = providers
    .filter((p) => p.enabled && p.has_api_key && p.default_model)
    .sort((a, b) => a.created_at.localeCompare(b.created_at))[0];
  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setNotice("");
    try {
      await action();
    } catch (e) {
      setNotice(String(e));
    } finally {
      setBusy(false);
    }
  }
  async function save() {
    const saved = await apiClient.patchSettings({
      ai_mode: mode,
      allow_cloud_fallback: mode === "hybrid" && fallback,
      default_model: model || null,
      monthly_budget_usd: budget === "" ? null : Number(budget),
    });
    useAppStore.getState().setSettings(saved);
    setNotice("Rute model tersimpan.");
  }
  async function local() {
    useAppStore
      .getState()
      .setSettings(
        await apiClient.patchSettings({
          ai_mode: "local",
          allow_cloud_fallback: false,
        }),
      );
    setNotice("Mode lokal aktif. Tidak ada pesan dikirim.");
  }
  async function diagnostics() {
    const { version } = await apiClient.getHealth();
    const data = {
      version,
      viewport: [innerWidth, innerHeight],
      theme: document.documentElement.dataset.theme ?? "Prism",
      motion: document.documentElement.dataset.motion ?? "system",
      ollama: !!models?.connected,
      streams: Object.values(streams).filter(Boolean).length,
    };
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = "kiln-diagnostics.json";
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 5000);
  }
  return (
    <main className="form-fields">
      {page === 5 && <Jump to={39} label="Buka Model Hub" />}
      <div className="row">
        <h1>{pages[page].title}</h1>
        <div className="fill" />
        {page === 5 && <Jump to={22} label="＋ Daftarkan model" />}
        {page === 36 && <Jump to={5} label="Model" />}
      </div>
      {notice && <p role="status">{notice}</p>}
      {page === 5 && (
        <>
          <div className="hero">
            <Wave />
            <em>
              {settings?.ai_mode?.toUpperCase()}　 /　{" "}
              {models?.connected ? "OLLAMA TERHUBUNG" : "OLLAMA OFFLINE"}
            </em>
            <h1>{models?.models.length ?? 0} model tersedia</h1>
            <div className="row">
              <button
                className="cta"
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    const m = await apiClient.listModels();
                    useAppStore.getState().setModelsState(m);
                    setNotice(
                      m.connected
                        ? "Model lokal diperbarui."
                        : "Ollama tidak terhubung.",
                    );
                  })
                }
              >
                Deteksi lokal
              </button>
              <Jump to={36} label="Atur rute" />
            </div>
          </div>
          <div className="pair">
            <div className="box">
              <h2>Model</h2>
              {models?.models.map((m) => (
                <div className="line" key={m.name}>
                  <div className="fill">
                    <b>{m.name}</b>
                    <br />
                    <small>
                      {["Ollama", m.parameter_size, m.quantization_level]
                        .filter(Boolean)
                        .join(" · ")}
                    </small>
                  </div>
                  <button
                    onClick={() => {
                      sessionStorage.setItem("kiln.test-model", m.name);
                      go(44);
                    }}
                  >
                    Uji
                  </button>
                </div>
              ))}
              <Row
                name="Impor GGUF"
                value="Melalui runtime yang mendukung"
                to={22}
                label="Impor"
              />
            </div>
            <div className="box">
              <h2>Penyedia</h2>
              <Row
                name="Ollama"
                value={settings?.ollama_base_url ?? "Belum dikonfigurasi"}
                to={9}
                label="Atur"
              />
              {providers.map((p) => (
                <Row
                  key={p.id}
                  name={p.display_name}
                  value={
                    p.enabled ? (p.default_model ?? "Tanpa model") : "Nonaktif"
                  }
                  to={33}
                  label="Kelola"
                />
              ))}
              <Row
                name="LiteLLM"
                value="Koneksi penyedia"
                to={33}
                label="Hubungkan"
              />
              <Row
                name="OpenAI-compatible"
                value="Endpoint khusus"
                to={33}
                label="Tambah"
              />
            </div>
          </div>
        </>
      )}
      {page === 36 && (
        <form
          className="pair"
          onSubmit={(e) => {
            e.preventDefault();
            void run(save);
          }}
        >
          <div className="box">
            <h2>Kebijakan</h2>
            <label>
              Mode AI
              <select aria-label="Mode AI"
                value={mode}
                onChange={(e) => setMode(e.target.value as typeof mode)}
              >
                <option value="hybrid">Hybrid</option>
                <option value="local">Lokal</option>
                <option value="cloud">Cloud</option>
              </select>
            </label>
            <label>
              Percakapan
              <select value={model} onChange={(e) => setModel(e.target.value)}>
                <option value="">Otomatis</option>
                {model && !models?.models.some((m) => m.name === model) && (
                  <option>{model}</option>
                )}
                {models?.models.map((m) => (
                  <option key={m.name}>{m.name}</option>
                ))}
              </select>
            </label>
            <Row
              name="Override agen"
              value="Model pilihan untuk grup dan agen"
              to={45}
              label="Atur"
            />
            <label>
              Anggaran bulanan (USD)
              <input
                type="number"
                min="0"
                step="any"
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                placeholder="Tanpa batas"
              />
            </label>
            <button className="cta" type="submit" disabled={busy || !settings}>
              Simpan
            </button>
          </div>
          <div className="box">
            <h2>Batas data</h2>
            <label>
              <input
                type="checkbox"
                checked={mode === "hybrid" && fallback}
                disabled={mode !== "hybrid"}
                onChange={(e) => setFallback(e.target.checked)}
              />{" "}
              Fallback cloud
            </label>
            <Row
              name="Tujuan cloud"
              value={provider?.display_name ?? "Belum dikonfigurasi"}
              to={33}
              label="Atur"
            />
            <Row
              name="Izin cloud"
              value="Periksa konteks sebelum mengirim"
              to={55}
              label="Tinjau"
            />
            <div className="row">
              <Jump to={38} />
              <Jump to={35} />
            </div>
          </div>
        </form>
      )}
      {page === 55 && (
        <div className="pair">
          <div className="box">
            <h2>Kirim konteks ke cloud?</h2>
            <Row
              name="Tujuan"
              value={
                provider
                  ? [provider.display_name, provider.default_model].join(" · ")
                  : "Belum dikonfigurasi"
              }
            />
            <Row
              name="Data"
              value="Pesan, lampiran teks, memori grup, konteks percakapan dan instruksi agen"
            />
            <Row
              name="Mode saat ini"
              value={settings?.ai_mode ?? "Memeriksa…"}
            />
            <div className="row">
              <button disabled={busy} onClick={() => run(local)}>
                Tetap lokal
              </button>
              <Jump to={0} label="Ke percakapan" />
            </div>
          </div>
          <div className="box">
            <h2>Pratinjau tersensor</h2>
            <p>
              Belum ada permintaan. Periksa isi pesan dan lampiran. Persetujuan
              hanya berlaku saat mengirim dari percakapan.
            </p>
            <Jump to={35} label="Privasi" />
          </div>
        </div>
      )}
      {page === 35 && (
        <div className="pair">
          <div className="box">
            <h2>Privasi</h2>
            <Row
              name="Data ke cloud"
              value={
                settings?.ai_mode === "local"
                  ? "Mode lokal"
                  : "Minta izin per permintaan"
              }
              to={36}
              label="Atur"
            />
            <Row name="Retensi chat" value="Manual" />
            <Row
              name="Kredensial"
              value="Disimpan terpisah di Windows Credential Manager"
            />
            <button disabled={busy} onClick={() => run(diagnostics)}>
              Unduh diagnostik tanpa isi pesan
            </button>
          </div>
          <div className="box">
            <Backup />
          </div>
        </div>
      )}
    </main>
  );
}
