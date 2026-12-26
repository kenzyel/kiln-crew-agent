import { go, pages, useRouteNumber } from "../../app/prism/Studio";
import { Ribbon } from "../../app/prism/Ribbon";
import { invoke } from "@tauri-apps/api/core";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Modal } from "../../components/Modal";
import { StateBlock } from "../../components/StateBlock";
import { StatusDot } from "../../components/StatusDot";
import {
  apiClient,
  type Artifact,
  type DownloadJob,
} from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import type {
  CloudProvider,
  CloudProviderType,
  UsageSummary,
} from "../../types/api";

function formatBytes(bytes: number | null): string {
  if (bytes === null || bytes <= 0) return "Unavailable";
  const gb = bytes / (1024 * 1024 * 1024);
  if (gb >= 1) return `${gb.toFixed(2)} GB`;
  return `${(bytes / (1024 * 1024)).toFixed(0)} MB`;
}

function ModelCard({ repo, revision }: { repo: string; revision: string }) {
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="my-2">
      <button
        type="button"
        disabled={busy}
        className="rounded-lg border p-2"
        onClick={async () => {
          if (text) return setText("");
          setBusy(true);
          setError("");
          try {
            const data = await apiClient.modelCard(repo, revision);
            setText(data.text || "Dokumen kosong.");
          } catch (e) {
            setError(
              e instanceof Error ? e.message : "Dokumen tidak tersedia.",
            );
          } finally {
            setBusy(false);
          }
        }}
      >
        {busy ? "Memuat..." : text ? "Tutup kartu model" : "Baca kartu model"}
      </button>
      {error && <p role="alert">{error}</p>}
      {text && (
        <pre
          tabIndex={0}
          className="max-h-80 overflow-auto whitespace-pre-wrap p-2"
        >
          {text}
        </pre>
      )}
    </div>
  );
}

function Catalog({ reload }: { reload: () => Promise<void> }) {
  const page = useRouteNumber();
  const installed = useAppStore((s) => s.modelsState?.models);
  const [repo, setRepo] = useState("");
  const [profile, setProfile] = useState("");
  const [order, setOrder] = useState(false);
  const [publicOnly, setPublicOnly] = useState(false);
  useEffect(() => {
    if (page === 39)
      apiClient
        .device()
        .then((info) =>
          setProfile(
            [
              info.ram ? Math.round(info.ram / 2 ** 30) + " GB RAM" : info.cpu,
              ...info.gpus.map((g) => Math.round(g.total / 1024) + " GB VRAM"),
              Math.floor(info.free_disk / 2 ** 30) + " GB tersedia",
            ].join(" / "),
          ),
        )
        .catch(() => setProfile("Profil perangkat tidak tersedia"));
  }, [page]);
  const [connected, setConnected] = useState(false);
  useEffect(() => {
    if (!apiClient.hubAccess) return;
    apiClient
      .hubAccess()
      .then((access) => setConnected(access.connected))
      .catch(() => setError("Status akses Hub tidak tersedia."));
  }, []);
  const [jobs, setJobs] = useState<DownloadJob[]>([]);
  const [artifact, setArtifact] = useState<Artifact | null>(null);
  const [pending, setPending] = useState(false);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    if (!apiClient.downloads) return;
    let closed = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const next = await apiClient.downloads();
        if (closed) return;
        setJobs(next);
        if (
          next.some((job) =>
            ["downloading", "verifying", "importing"].includes(job.status),
          )
        ) {
          timer = setTimeout(poll, 1200);
        } else if (next.some((job) => job.status === "installed")) {
          void reload();
        }
      } catch {
        if (!closed) setError("Status unduhan tidak tersedia");
      }
    }
    void poll();
    return () => {
      closed = true;
      clearTimeout(timer);
    };
  }, [refresh, reload]);
  async function perform(action: () => Promise<unknown>) {
    if (pending) return;
    setPending(true);
    setError("");
    try {
      await action();
      setRefresh((value) => value + 1);
      setArtifact(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Operasi gagal");
    } finally {
      setPending(false);
    }
  }
  const [results, setResults] =
    useState<Awaited<ReturnType<typeof apiClient.searchCatalog>>>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const query = String(new FormData(event.currentTarget).get("query"));
    setBusy(true);
    setResults(undefined);
    setRepo("");
    setError("");
    try {
      setResults(await apiClient.searchCatalog(query));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Katalog tidak tersedia");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="prism-catalog rounded-xl">
      {page === 39 && (
        <div className="prism-banner">
          <Ribbon />
          <small>HUGGING FACE / KATALOG</small>
          <h1>Temukan model lokal</h1>
          <p>{profile}</p>
          <button onClick={() => go(34)}>Profil perangkat</button>
          <button onClick={() => go(46)}>Akses Hub</button>
        </div>
      )}
      {page === 46 && (
        <details open className="my-3">
          <summary>
            Akses Hugging Face / {connected ? "Terhubung" : "Publik"}
          </summary>
          {connected ? (
            <button
              disabled={pending}
              onClick={() =>
                perform(async () => {
                  await apiClient.disconnectHub();
                  setResults(undefined);
                  setConnected(false);
                })
              }
            >
              Putuskan akses dan bersihkan hasil
            </button>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const token = String(
                  new FormData(e.currentTarget).get("token"),
                );
                e.currentTarget.reset();
                void perform(async () => {
                  const access = await apiClient.connectHub(token);
                  setConnected(access.connected);
                });
              }}
            >
              <p>
                Gunakan token baca. Kiln memeriksanya di huggingface.co dan
                menyimpannya di Credential Manager.
              </p>
              <input
                type="password"
                autoComplete="off"
                name="token"
                aria-label="Token baca Hugging Face"
                placeholder="hf_..."
                required
                className="rounded-lg border p-2"
              />
              <button disabled={pending} className="ml-2 rounded-lg border p-2">
                Hubungkan
              </button>
            </form>
          )}
        </details>
      )}
      {[39, 40, 41].includes(page) && (
        <>
          <form onSubmit={search} className="my-3 flex gap-2">
            <input
              name="query"
              required
              minLength={2}
              maxLength={100}
              aria-label="Nama model GGUF"
              className="min-w-0 flex-1 rounded-lg border border-[var(--border-subtle)] px-3"
              placeholder="Nama model atau penerbit"
            />
            <button disabled={busy} className="prism-active rounded-lg p-2">
              {busy ? "Mencari..." : "Cari di Hugging Face"}
            </button>
          </form>
          {error && <p role="alert">{error}</p>}
          <div className="flex flex-wrap gap-2">
            <button
              aria-pressed={publicOnly}
              onClick={() => setPublicOnly(!publicOnly)}
            >
              Filter / {publicOnly ? "Publik" : "Semua"}
            </button>
            <button aria-pressed={order} onClick={() => setOrder(!order)}>
              Urutkan / {order ? "Unduhan" : "Relevansi"}
            </button>
          </div>
          {results?.length === 0 && <p>Tidak ada hasil GGUF.</p>}
          {page === 39 && !results && !busy && installed?.length ? (
            <div className="catalog-grid">
              {installed.map((m) => (
                <div key={m.name} className="local-model-card">
                  <small>OLLAMA · {formatBytes(m.size_bytes)}</small>
                  <h2>{m.name}</h2>
                  <p>
                    {[m.parameter_size, m.quantization_level]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                  <button
                    onClick={() => {
                      sessionStorage.setItem("kiln.test-model", m.name);
                      go(44);
                    }}
                  >
                    Uji percakapan
                  </button>
                </div>
              ))}
            </div>
          ) : null}
          {page !== 39 && !results && !busy && (
            <p>Cari model untuk melihat detail dan pilihan berkas GGUF.</p>
          )}
          <div className="catalog-grid">
            {results
              ?.filter(
                (item) =>
                  (!publicOnly || !item.restricted) &&
                  (page === 39 || !repo || item.repo === repo),
              )
              .sort((a, b) =>
                order ? (b.downloads ?? 0) - (a.downloads ?? 0) : 0,
              )
              .map((item) => (
                <details
                  key={item.repo}
                  open={page === 41 || page === 40}
                  className="break-all border-t border-[var(--border-subtle)] py-2"
                >
                  <summary>
                    {item.repo} &#183;{" "}
                    {item.license ?? "Lisensi tidak diketahui"}
                  </summary>
                  {page === 39 && (
                    <button
                      onClick={() => {
                        setRepo(item.repo);
                        go(40);
                      }}
                    >
                      Detail model
                    </button>
                  )}
                  {page === 40 && (
                    <button
                      onClick={() => {
                        setRepo(item.repo);
                        go(41);
                      }}
                    >
                      Pilih berkas →
                    </button>
                  )}
                  {page === 41 && (
                    <button onClick={() => go(40)}>Kembali</button>
                  )}
                  <p>Revisi {item.revision}</p>
                  <ModelCard
                    key={item.revision}
                    repo={item.repo}
                    revision={item.revision}
                  />
                  <p>
                    {item.updated &&
                      new Date(item.updated).toLocaleDateString()}{" "}
                    / {item.downloads ?? "-"} unduhan
                  </p>
                  {item.tags?.map((tag) => <p key={tag}>{tag}</p>)}
                  {item.restricted && <p>Akses terbatas</p>}
                  <ul>
                    {item.files.map((file) => (
                      <li key={file}>
                        <button
                          disabled={pending || (item.restricted && !connected)}
                          className="py-1 text-left underline"
                          onClick={async () => {
                            setPending(true);
                            setError("");
                            try {
                              setArtifact(
                                await apiClient.inspectArtifact(
                                  item.repo,
                                  item.revision,
                                  file,
                                ),
                              );
                            } catch (err) {
                              setError(
                                err instanceof Error
                                  ? err.message
                                  : "Metadata tidak tersedia",
                              );
                            } finally {
                              setPending(false);
                            }
                          }}
                        >
                          {file}
                        </button>
                      </li>
                    ))}
                  </ul>
                  {!item.files.length && (
                    <p>Tidak ada GGUF di direktori utama.</p>
                  )}
                </details>
              ))}
          </div>
        </>
      )}
      {![39, 40, 41].includes(page) && error && <p role="alert">{error}</p>}
      <Modal
        open={!!artifact}
        title="Tinjau unduhan"
        onClose={() => setArtifact(null)}
      >
        {artifact && (
          <div className="space-y-3 break-all">
            <p>
              {artifact.repo} / {artifact.filename}
            </p>
            <p>Revisi {artifact.revision}</p>
            <p>SHA-256 {artifact.digest}</p>
            <p>
              {formatBytes(artifact.size)} ke penyimpanan Kiln. Sediakan ruang
              tambahan untuk salinan Ollama.
            </p>
            {error && <p role="alert">{error}</p>}
            <button
              className="prism-active rounded-lg p-2"
              disabled={pending}
              onClick={() => perform(() => apiClient.download(artifact))}
            >
              Unduh dari Hugging Face
            </button>
          </div>
        )}
      </Modal>
      {page === 22 && (
        <label className="mt-4 block">
          Impor berkas lokal GGUF
          <input
            className="block max-w-full p-2"
            type="file"
            accept=".gguf"
            disabled={pending}
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (
                file &&
                window.confirm(
                  `Salin ${file.name} (${formatBytes(file.size)}) ke penyimpanan Kiln?`,
                )
              ) {
                void perform(() => apiClient.importLocal(file));
              }
            }}
          />
        </label>
      )}
      {[22, 42, 56, 62].includes(page) && (
        <>
          {!jobs.length && (
            <div className="my-4">
              <p>Belum ada transfer.</p>
              <button onClick={() => go(39)}>Jelajahi Model Hub</button>
            </div>
          )}
          {jobs.length > 0 && <h3 className="mt-4 font-semibold">Unduhan</h3>}
          {jobs.map(
            ({
              artifact: file,
              status,
              received,
              bytes_per_second: speed,
              error: problem,
            }) => (
              <div
                key={file.digest}
                className="my-2 space-y-1 break-all rounded-lg border p-3"
              >
                <p>
                  {file.filename} / {status}
                </p>
                {page === 56 && (
                  <>
                    <p>
                      {file.repo} / {file.revision}
                    </p>
                    <code>SHA-256 {file.digest}</code>
                  </>
                )}
                {page !== 56 && (
                  <button onClick={() => go(56)}>Detail sumber</button>
                )}
                {file.repo === "local/file" && (
                  <p>Sumber lokal. Keaslian belum diverifikasi.</p>
                )}
                <progress className="w-full" value={received} max={file.size} />
                <p>
                  {received.toLocaleString()} / {file.size.toLocaleString()}{" "}
                  byte
                </p>
                {status === "downloading" && speed > 0 && (
                  <p>
                    {(speed / 1048576).toFixed(2)} MiB/s / perkiraan{" "}
                    {Math.ceil((file.size - received) / speed)} detik
                  </p>
                )}
                {problem && <p role="alert">{problem}</p>}
                {status === "installed" && (
                  <p>Ollama: kiln-{file.digest.slice(0, 24)}:latest</p>
                )}
                <div className="flex gap-4">
                  {status === "downloading" && (
                    <button
                      disabled={pending}
                      onClick={() =>
                        perform(() =>
                          apiClient.transferAction(file.digest, "pause"),
                        )
                      }
                    >
                      Jeda
                    </button>
                  )}
                  {["paused", "failed", "cancelled"].includes(status) && (
                    <button
                      disabled={pending}
                      onClick={() => setArtifact(file)}
                    >
                      Tinjau dan lanjutkan
                    </button>
                  )}
                  {["paused", "failed", "downloading"].includes(status) && (
                    <button
                      disabled={pending}
                      onClick={() => {
                        if (
                          window.confirm("Batalkan dan hapus berkas parsial?")
                        )
                          void perform(() =>
                            apiClient.transferAction(file.digest, "cancel"),
                          );
                      }}
                    >
                      Batalkan
                    </button>
                  )}
                  {["verified", "local"].includes(status) && (
                    <button
                      disabled={pending}
                      onClick={() => {
                        if (
                          file.repo !== "local/file" ||
                          window.confirm(
                            "Saya memercayai sumber lokal ini. Impor ke Ollama?",
                          )
                        )
                          void perform(() =>
                            apiClient.transferAction(file.digest, "install"),
                          );
                      }}
                    >
                      Impor ke Ollama lokal
                    </button>
                  )}
                </div>
              </div>
            ),
          )}
        </>
      )}
    </section>
  );
}

type Check = Awaited<ReturnType<typeof apiClient.checkModel>>;
const capabilities = ["chat", "structured", "tools"] as const;

export function ModelCheck({ name }: { name: string }) {
  const [samples, setSamples] = useState<Check[]>([]);
  const [profile, setProfile] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [assigned, setAssigned] = useState("");
  const [requirement, setRequirement] =
    useState<(typeof capabilities)[number]>("chat");
  const conversation = useAppStore((s) =>
    s.conversations.find((c) => c.id === s.selectedConversationId),
  );
  const result = samples[0];
  async function measure(count: number) {
    setBusy(true);
    setError("");
    setSamples([]);
    setAssigned("");
    try {
      const readings: Check[] = [];
      if (count > 1) {
        const info = await apiClient.device();
        setProfile(
          [
            info.cpu,
            formatBytes(info.ram),
            ...info.gpus.map((g) => g.name),
          ].join(" / "),
        );
      } else setProfile("");
      for (let i = 0; i < count; i++) {
        const next = await apiClient.checkModel(name);
        if (
          i &&
          (readings[0].digest !== next.digest ||
            readings[0].version !== next.version)
        )
          throw new Error("Model atau runtime berubah. Ulangi benchmark.");
        readings.push(next);
      }
      setSamples(readings);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Pengujian gagal");
    } finally {
      setBusy(false);
    }
  }
  async function assign() {
    if (
      !conversation ||
      !result ||
      !samples.every((r) => r[requirement].passed)
    )
      return;
    setBusy(true);
    setError("");
    try {
      const current = await apiClient.checkModel(name);
      if (
        result.digest !== current.digest ||
        result.version !== current.version ||
        !current[requirement].passed
      )
        throw new Error("Hasil berubah. Uji ulang model ini.");
      const saved = await apiClient.updateConversation(conversation.id, {
        expected_updated_at: conversation.updated_at,
        default_model_name: name,
        default_model_provider: "ollama",
      });
      useAppStore.setState((s) => ({
        conversations: s.conversations.map((c) =>
          c.id === saved.id ? saved : c,
        ),
        modelByConversation: { ...s.modelByConversation, [saved.id]: name },
        selectedModel:
          s.selectedConversationId === saved.id ? name : s.selectedModel,
      }));
      setAssigned(saved.title);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Penugasan gagal");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="max-w-full break-words">
      <button
        type="button"
        disabled={busy}
        className="rounded-lg border p-2"
        onClick={() => void measure(1)}
      >
        {busy ? "Menguji..." : "Uji kemampuan lokal"}
      </button>
      <button
        type="button"
        disabled={busy}
        className="ml-2 rounded-lg border p-2"
        onClick={() => void measure(3)}
      >
        Benchmark 3 putaran
      </button>
      {error && <p role="alert">{error}</p>}
      {result && (
        <div>
          <p>
            Ollama {result.version} / {result.digest.slice(0, 12)}
          </p>
          <p>{profile}</p>
          {capabilities.map((key) => {
            const times = samples.map((r) => r[key].ms).sort((a, b) => a - b);
            const successes = samples.filter((r) => r[key].passed).length;
            return (
              <p key={key}>
                {key} / Lulus {successes} dari {samples.length} / median{" "}
                {times[Math.floor(times.length / 2)]} ms
              </p>
            );
          })}
          <small>
            Chat mengharuskan persis angka 4. Alat memakai simulasi.
          </small>
          {conversation && !conversation.archived && (
            <div>
              <label>
                Kemampuan wajib
                <select
                  value={requirement}
                  disabled={busy}
                  onChange={(e) =>
                    setRequirement(e.target.value as typeof requirement)
                  }
                >
                  {capabilities.map((k) => (
                    <option key={k}>{k}</option>
                  ))}
                </select>
              </label>
              <button
                className="rounded-lg border p-2"
                disabled={busy || !samples.every((s) => s[requirement].passed)}
                onClick={() => void assign()}
              >
                Tetapkan ke {conversation.title}
              </button>
              <p>Preferensi model khusus agen tetap diutamakan.</p>
              {assigned && (
                <p role="status">Model tersimpan untuk {assigned}</p>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function ModelsView() {
  const [resident,setResident]=useState<string[]|null>(null);
  const [changing,setChanging]=useState(false);
  async function changeResident(name:string){
    setChanging(true);
    try{
      const next=await apiClient.residentModels(name,!resident?.includes(name));
      setResident(next);
      setError(null);
    }catch(e){setError(String(e));}finally{setChanging(false);}
  }
  const page = useRouteNumber();
  const modelsState = useAppStore((s) => s.modelsState);
  const setModelsState = useAppStore((s) => s.setModelsState);
  const settings = useAppStore((s) => s.settings);
  const setSettings = useAppStore((s) => s.setSettings);
  const setSelectedModel = useAppStore((s) => s.setSelectedModel);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [savingModel, setSavingModel] = useState<string | null>(null);

  const [cloudProviders, setCloudProviders] = useState<CloudProvider[]>([]);
  const [usageSummary, setUsageSummary] = useState<UsageSummary | null>(null);
  const [cloudError, setCloudError] = useState<string | null>(null);
  const [testResultById, setTestResultById] = useState<
    Record<string, { state: "pending" | "ok" | "error"; text: string }>
  >({});
  const [busyProviderId, setBusyProviderId] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [pName, setPName] = useState("");
  const [pDisplay, setPDisplay] = useState("");
  const [pType, setPType] = useState<CloudProviderType>("openai");
  const [pModel, setPModel] = useState("gpt-4o-mini");
  const [pBase, setPBase] = useState("");
  const [pApiKey, setPApiKey] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const loadModels = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      if (location.hash==="#p43") void apiClient.residentModels().then(setResident).catch(()=>setResident(null));
      const data = await apiClient.listModels();
      setModelsState(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to query local models.",
      );
    } finally {
      setLoading(false);
    }
  }, [setModelsState]);

  const loadCloudData = useCallback(async () => {
    if (typeof apiClient.listCloudProviders !== "function") return;
    setCloudError(null);
    try {
      const [provs, sum] = await Promise.all([
        apiClient.listCloudProviders(),
        apiClient.getUsageSummary(),
      ]);
      setCloudProviders(provs);
      setUsageSummary(sum);
    } catch (err) {
      setCloudError(
        err instanceof Error ? err.message : "Failed to load cloud providers.",
      );
    }
  }, []);

  useEffect(() => {
    void loadModels();
    void loadCloudData();
  }, [loadModels, loadCloudData,page]);

  const handleSetDefault = async (modelName: string) => {
    setSavingModel(modelName);
    try {
      const updated = await apiClient.patchSettings({
        default_model: modelName,
      });
      setSettings(updated);
      setSelectedModel(modelName);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to save default model.",
      );
    } finally {
      setSavingModel(null);
    }
  };

  const resetModal = () => {
    setPName("");
    setPDisplay("");
    setPType("openai");
    setPModel("gpt-4o-mini");
    setPBase("");
    setPApiKey("");
    setFormError(null);
    setModalOpen(false);
  };

  const handleCreateProvider = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setFormError(null);
    try {
      const created = await apiClient.createCloudProvider({
        name: pName.trim().toLowerCase(),
        display_name: pDisplay.trim(),
        provider_type: pType,
        default_model: pModel.trim() || null,
        api_base: pBase.trim() || null,
        enabled: true,
        api_key: pApiKey.trim() || null,
      });
      setCloudProviders((prev) => [...prev, created]);
      resetModal();
    } catch (err) {
      setFormError(
        err instanceof Error ? err.message : "Failed to add cloud provider.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleProvider = async (cp: CloudProvider) => {
    if (busyProviderId) return;
    setBusyProviderId(cp.id);
    setCloudError(null);
    try {
      const updated = await apiClient.updateCloudProvider(cp.id, {
        enabled: !cp.enabled,
      });
      setCloudProviders((prev) =>
        prev.map((p) => (p.id === updated.id ? updated : p)),
      );
    } catch (err) {
      setCloudError(
        err instanceof Error ? err.message : "Failed to update provider.",
      );
    } finally {
      setBusyProviderId(null);
    }
  };

  const handleTestProvider = async (cp: CloudProvider) => {
    if (busyProviderId) return;
    setBusyProviderId(cp.id);
    setTestResultById((prev) => ({
      ...prev,
      [cp.id]: { state: "pending", text: "Testing connection..." },
    }));
    try {
      const res = await apiClient.testCloudProvider(cp.id);
      setTestResultById((prev) => ({
        ...prev,
        [cp.id]: {
          state: res.connected ? "ok" : "error",
          text: res.connected
            ? res.latency_ms !== null
              ? `Connected (${res.latency_ms} ms)`
              : "Connected (latency unavailable)"
            : (res.error ?? "Connection failed"),
        },
      }));
    } catch (err) {
      setTestResultById((prev) => ({
        ...prev,
        [cp.id]: {
          state: "error",
          text: err instanceof Error ? err.message : "Test failed",
        },
      }));
    } finally {
      setBusyProviderId(null);
    }
  };

  const handleDeleteProvider = async (cp: CloudProvider) => {
    if (busyProviderId) return;
    if (
      !window.confirm(
        `Delete cloud provider '${cp.display_name}' and remove its stored API key?`,
      )
    ) {
      return;
    }
    setBusyProviderId(cp.id);
    setCloudError(null);
    try {
      await apiClient.deleteCloudProvider(cp.id);
      setCloudProviders((prev) => prev.filter((p) => p.id !== cp.id));
      setTestResultById((prev) => {
        const next = { ...prev };
        delete next[cp.id];
        return next;
      });
    } catch (err) {
      setCloudError(
        err instanceof Error ? err.message : "Failed to delete provider.",
      );
    } finally {
      setBusyProviderId(null);
    }
  };

  return (
    <section className="mx-auto flex h-full w-full max-w-4xl flex-col gap-6 p-6">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
        <div>
          <h1 className="text-[18px] font-semibold text-[var(--text-primary)]">
            {pages[page]?.title ?? "Model Hub"}
          </h1>
          <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
            Kelola model lokal, penyedia cloud, dan unduhan terverifikasi.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {modelsState &&
            !modelsState.connected &&
            "__TAURI_INTERNALS__" in window &&
            /^http:\/\/(127\.0\.0\.1|localhost):11434\/?$/.test(
              modelsState.base_url,
            ) && (
              <button
                className="prism-active rounded-lg p-2"
                disabled={loading}
                onClick={async () => {
                  setLoading(true);
                  try {
                    await invoke("start_local_ollama");
                    await loadModels();
                  } catch (err) {
                    setError(String(err));
                    setLoading(false);
                  }
                }}
              >
                Jalankan Ollama
              </button>
            )}
          {modelsState && (
            <StatusDot
              tone={modelsState.connected ? "ok" : "error"}
              label={
                modelsState.connected ? "Ollama connected" : "Ollama offline"
              }
            />
          )}
          <button
            type="button"
            onClick={() => {
              void loadModels();
              void loadCloudData();
            }}
            disabled={loading}
            className="min-h-[36px] rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3.5 py-1.5 text-[13px] font-medium text-[var(--text-primary)] hover:border-[var(--accent-ember)]"
          >
            {loading ? "Refreshing..." : "Refresh"}
          </button>
        </div>
      </header>
      {page !== 39 && (
        <div className="flex flex-wrap gap-2 studio-links">
          {[39, 22, 43, 42, 23, 45, 33]
            .filter((i) => i !== page)
            .map((i) => (
              <button key={i} onClick={() => go(i)}>
                {pages[i].title}
              </button>
            ))}
        </div>
      )}
      {page === 39 && (
        <div className="studio-links">
          <button onClick={() => go(22)}>Impor lokal</button>
          <button onClick={() => go(43)}>Model saya</button>
        </div>
      )}
      {[39, 22, 40, 41, 42, 46, 56, 62].includes(page) && (
        <Catalog reload={loadModels} />
      )}

      {[0, 23, 43, 44, 45].includes(page) && (
        <div className="flex flex-col gap-3">
          <h2 className="text-[14px] font-semibold text-[var(--text-primary)]">
            Local Models (Ollama)
          </h2>
          {loading && !modelsState ? (
            <StateBlock kind="loading" title="Checking Ollama models..." />
          ) : error ? (
            <StateBlock
              kind="error"
              title="Could not query models"
              description={error}
              actionLabel="Retry"
              onAction={() => void loadModels()}
            />
          ) : modelsState && !modelsState.connected ? (
            <StateBlock
              kind="error"
              title="Ollama is offline"
              description={
                modelsState.error ||
                `Cannot connect to ${modelsState.base_url}.`
              }
              actionLabel="Retry Connection"
              onAction={() => void loadModels()}
              extra={
                <div className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-[12px] text-[var(--text-secondary)]">
                  <div className="mb-1 text-[var(--text-primary)]">
                    Quick local setup (PowerShell):
                  </div>
                  <div>ollama serve</div>
                  <div>ollama pull qwen3.5:2b</div>
                </div>
              }
            />
          ) : modelsState && modelsState.models.length === 0 ? (
            <StateBlock
              kind="empty"
              title="No local models installed"
              description={`Ollama is reachable at ${modelsState.base_url}, but no models are installed yet.`}
              actionLabel="Refresh List"
              onAction={() => void loadModels()}
              extra={
                <div className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-[12px] text-[var(--text-secondary)]">
                  <div>ollama pull qwen3.5:2b</div>
                  <div>ollama pull qwen2.5-coder:1.5b</div>
                </div>
              }
            />
          ) : (
            <div className="flex flex-col gap-2.5">
              {modelsState?.models.map((model) => {
                const isDefault = settings?.default_model === model.name;
                return (
                  <div
                    key={model.name}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3.5"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[14px] font-medium text-[var(--text-primary)]">
                          {model.name}
                        </span>
                        {isDefault && (
                          <span className="rounded-[4px] border border-[var(--accent-ember)]/50 bg-[var(--accent-ember)]/10 px-1.5 py-0.5 text-[11px] font-medium text-[var(--accent-ember-text)]">
                            Default
                          </span>
                        )}
                      </div>
                      <div className="mt-1 flex flex-wrap gap-3 font-mono text-[12px] text-[var(--text-secondary)]">
                        <span>Size: {formatBytes(model.size_bytes)}</span>
                        <span>
                          Params: {model.parameter_size ?? "Unavailable"}
                        </span>
                        <span>
                          Quant: {model.quantization_level ?? "Unavailable"}
                        </span>
                      </div>
                    </div>
                    {page===43&&<>
                      <button className="rounded-lg border p-2" type="button" disabled={changing||!resident}
                        onClick={()=>void changeResident(model.name)}>{resident?(resident.includes(model.name)?"Unload":"Load"):"Status tidak tersedia"}</button>
                      <button className="rounded-lg border p-2" onClick={()=>{sessionStorage.setItem("kiln.test-model",model.name);go(44)}}>Uji</button>
                    </>}
                    <ModelCheck name={model.name} />
                    <button
                      type="button"
                      disabled={isDefault || savingModel === model.name}
                      onClick={() => void handleSetDefault(model.name)}
                      className="min-h-[34px] rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-[12px] font-medium text-[var(--text-primary)] hover:border-[var(--accent-ember)]"
                    >
                      {isDefault
                        ? "Default Active"
                        : savingModel === model.name
                          ? "Saving..."
                          : "Set as Default"}
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {(page === 33 || page === 0) && (
        <div className="flex flex-col gap-3 border-t border-[var(--border-subtle)] pt-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-[14px] font-semibold text-[var(--text-primary)]">
                Cloud Providers (LiteLLM + OS Keyring)
              </h2>
              <p className="text-[12px] text-[var(--text-secondary)]">
                API keys are stored only in Windows Credential Manager, never in
                SQLite plaintext.
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                setFormError(null);
                setModalOpen(true);
              }}
              className="min-h-[34px] rounded-[6px] bg-[var(--accent-ember)] px-3.5 py-1.5 text-[12px] font-semibold text-[#121110] hover:bg-[var(--accent-ember-hover)]"
            >
              Add Cloud Provider
            </button>
          </div>

          {cloudError && (
            <div
              role="alert"
              className="rounded-[6px] border border-[var(--status-error)]/40 bg-[var(--status-error)]/10 px-3 py-2 text-[12px] text-[var(--status-error)]"
            >
              {cloudError}
            </div>
          )}

          {usageSummary && (
            <div className="grid grid-cols-1 gap-3 rounded-[8px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3.5 font-mono text-[12px] xl:grid-cols-4">
              <div>
                <div className="text-[11px] text-[var(--text-muted)]">
                  AI Mode
                </div>
                <div className="text-[var(--text-primary)]">
                  {usageSummary.ai_mode}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-[var(--text-muted)]">
                  Spend ({usageSummary.month_label})
                </div>
                <div className="text-[var(--accent-ember-text)]">
                  ${usageSummary.current_month_cloud_spend_usd.toFixed(4)}
                  {(usageSummary.unpriced_cloud_requests ?? 0) > 0
                    ? ` (+${usageSummary.unpriced_cloud_requests} unpriced)`
                    : ""}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-[var(--text-muted)]">
                  Monthly Budget
                </div>
                <div className="text-[var(--text-primary)]">
                  {usageSummary.monthly_budget_usd !== null
                    ? `$${usageSummary.monthly_budget_usd.toFixed(2)}`
                    : "Unlimited"}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-[var(--text-muted)]">
                  Cloud Fallbacks
                </div>
                <div className="text-[var(--text-primary)]">
                  {usageSummary.fallback_count}
                </div>
              </div>
            </div>
          )}

          {cloudProviders.length === 0 ? (
            <div className="rounded-[8px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 text-[12.5px] text-[var(--text-muted)]">
              No cloud providers configured. Stay 100% local with Ollama or add
              OpenAI, Anthropic, Gemini, or OpenRouter for hybrid routing.
            </div>
          ) : (
            <div className="flex flex-col gap-2.5">
              {cloudProviders.map((cp) => {
                const testRes = testResultById[cp.id];
                return (
                  <article
                    key={cp.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3"
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[14px] font-semibold text-[var(--text-primary)]">
                          {cp.display_name}
                        </span>
                        <span className="font-mono text-[11.5px] text-[var(--text-muted)]">
                          {cp.provider_type} /{" "}
                          {cp.default_model ?? "No default model"}
                        </span>
                        <StatusDot
                          tone={cp.enabled ? "ok" : "muted"}
                          label={cp.enabled ? "Enabled" : "Disabled"}
                        />
                      </div>
                      <div className="mt-1 font-mono text-[11.5px] text-[var(--text-secondary)]">
                        API Key:{" "}
                        {cp.has_api_key
                          ? `Stored (${cp.key_hint ?? "****"})`
                          : "Not set"}
                      </div>
                      {testRes && (
                        <div
                          role={testRes.state === "error" ? "alert" : "status"}
                          className={`mt-1 text-[11.5px] ${
                            testRes.state === "ok"
                              ? "text-[var(--status-ok)]"
                              : testRes.state === "error"
                                ? "text-[var(--status-error)]"
                                : "text-[var(--text-secondary)]"
                          }`}
                        >
                          {testRes.text}
                        </div>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        disabled={busyProviderId === cp.id}
                        aria-label={`Test ${cp.display_name}`}
                        onClick={() => void handleTestProvider(cp)}
                        className="rounded-[6px] border border-[var(--border-subtle)] px-2.5 py-1 text-[12px] text-[var(--text-secondary)] hover:border-[var(--accent-ember)] hover:text-[var(--text-primary)] disabled:opacity-40"
                      >
                        Test
                      </button>
                      <button
                        type="button"
                        disabled={busyProviderId === cp.id}
                        aria-label={`${cp.enabled ? "Disable" : "Enable"} ${cp.display_name}`}
                        onClick={() => void handleToggleProvider(cp)}
                        className="rounded-[6px] border border-[var(--border-subtle)] px-2.5 py-1 text-[12px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] disabled:opacity-40"
                      >
                        {cp.enabled ? "Disable" : "Enable"}
                      </button>
                      <button
                        type="button"
                        disabled={busyProviderId === cp.id}
                        aria-label={`Delete ${cp.display_name}`}
                        onClick={() => void handleDeleteProvider(cp)}
                        className="rounded-[6px] border border-[var(--status-error)]/40 px-2.5 py-1 text-[12px] text-[var(--status-error)] disabled:opacity-40"
                      >
                        Delete
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      )}

      <Modal open={modalOpen} title="Add Cloud Provider" onClose={resetModal}>
        <form
          onSubmit={(e) => void handleCreateProvider(e)}
          className="flex flex-col gap-3"
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label
                htmlFor="cp-name"
                className="mb-1 block text-[12px] text-[var(--text-secondary)]"
              >
                Slug ID
              </label>
              <input
                id="cp-name"
                type="text"
                value={pName}
                onChange={(e) => setPName(e.target.value)}
                placeholder="openai"
                required
                className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-mono text-[13px] text-[var(--text-primary)]"
              />
            </div>
            <div>
              <label
                htmlFor="cp-display"
                className="mb-1 block text-[12px] text-[var(--text-secondary)]"
              >
                Display Name
              </label>
              <input
                id="cp-display"
                type="text"
                value={pDisplay}
                onChange={(e) => setPDisplay(e.target.value)}
                placeholder="OpenAI"
                required
                className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-[13px] text-[var(--text-primary)]"
              />
            </div>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label
                htmlFor="cp-type"
                className="mb-1 block text-[12px] text-[var(--text-secondary)]"
              >
                Provider Type
              </label>
              <select
                id="cp-type"
                value={pType}
                onChange={(e) => setPType(e.target.value as CloudProviderType)}
                className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-[13px] text-[var(--text-primary)]"
              >
                <option value="openai">OpenAI</option>
                <option value="anthropic">Anthropic</option>
                <option value="gemini">Google Gemini</option>
                <option value="openrouter">OpenRouter</option>
                <option value="openai_compatible">OpenAI-Compatible</option>
              </select>
            </div>
            <div>
              <label
                htmlFor="cp-model"
                className="mb-1 block text-[12px] text-[var(--text-secondary)]"
              >
                Default Model
              </label>
              <input
                id="cp-model"
                type="text"
                value={pModel}
                onChange={(e) => setPModel(e.target.value)}
                placeholder="gpt-4o-mini"
                className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-mono text-[13px] text-[var(--text-primary)]"
              />
            </div>
          </div>
          <div>
            <label
              htmlFor="cp-key"
              className="mb-1 block text-[12px] text-[var(--text-secondary)]"
            >
              API Key (stored in OS Credential Manager)
            </label>
            <input
              id="cp-key"
              type="password"
              autoComplete="new-password"
              value={pApiKey}
              onChange={(e) => setPApiKey(e.target.value)}
              placeholder="sk-..."
              className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-mono text-[13px] text-[var(--text-primary)]"
            />
          </div>
          <div>
            <label
              htmlFor="cp-base"
              className="mb-1 block text-[12px] text-[var(--text-secondary)]"
            >
              Custom API Base URL (optional)
            </label>
            <input
              id="cp-base"
              type="url"
              value={pBase}
              onChange={(e) => setPBase(e.target.value)}
              placeholder="https://api.openai.com/v1"
              className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-mono text-[13px] text-[var(--text-primary)]"
            />
          </div>
          {formError && (
            <p role="alert" className="text-[12px] text-[var(--status-error)]">
              {formError}
            </p>
          )}
          <div className="mt-2 flex justify-end gap-2">
            <button
              type="button"
              onClick={resetModal}
              className="rounded-[6px] border border-[var(--border-subtle)] px-3.5 py-1.5 text-[12.5px] text-[var(--text-secondary)]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-[6px] bg-[var(--accent-ember)] px-4 py-1.5 text-[12.5px] font-semibold text-[#121110]"
            >
              {submitting ? "Saving..." : "Save Provider"}
            </button>
          </div>
        </form>
      </Modal>
    </section>
  );
}
