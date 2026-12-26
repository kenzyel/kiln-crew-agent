import { useEffect, useState } from "react";
import { useAppStore } from "../../stores/appStore";
import { apiClient } from "../../lib/apiClient";
import { go, Wave, pages } from "./Studio";
import type {
  AppSettings,
  WorkflowSummary,
  WorkflowDetail,
} from "../../types/api";

function Link({ id, label }: { id: number; label?: string }) {
  return <button onClick={() => go(id)}>{label ?? pages[id].title}</button>;
}
function Heading({ id, to }: { id: number; to: number }) {
  return (
    <div className="row">
      <h1>{pages[id].title}</h1>
      <div className="fill" />
      <Link id={to} />
    </div>
  );
}
export function Details({ page }: { page: number }) {
  const agents = useAppStore((s) => s.agents);
  const models = useAppStore((s) => s.modelsState);
  const settings = useAppStore((s) => s.settings);
  const groups = useAppStore((s) => s.conversations);
  const selected = useAppStore((s) => s.selectedConversationId);
  const projects = useAppStore((s) => s.projects);
  const current = groups.find((g) => g.id === selected && g.member_ids);
  const runId = useAppStore((s) => s.selectedWorkflowId);
  const taskId = useAppStore((s) => s.selectedTaskId);
  const [device, setDevice] =
    useState<Awaited<ReturnType<typeof apiClient.device>>>();
  const [jobs, setJobs] = useState<WorkflowSummary[]>([]);
  const [detail, setDetail] = useState<WorkflowDetail>();
  const [report, setReport] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [memory, setMemory] = useState(current?.group_memory ?? "");
  const [limit, setLimit] = useState(current?.step_limit ?? 12);
  const [ready, setReady] = useState(false);
  const [mode, setMode] = useState<AppSettings["ai_mode"]>(
    settings?.ai_mode ?? "local",
  );
  const agent =
    agents.find((a) => a.id === sessionStorage.getItem("kiln.detail")) ??
    agents[0];
  const project = projects.find((p) => p.id === current?.project_id);
  useEffect(() => {
    setMode(settings?.ai_mode ?? "local");
  }, [settings?.ai_mode]);
  useEffect(() => {
    setMemory(current?.group_memory ?? "");
    setLimit(current?.step_limit ?? 12);
  }, [current?.id, current?.group_memory, current?.step_limit]);
  useEffect(() => {
    let live = true;
    const fail = (e: unknown) => {
      if (live) setNotice(String(e));
    };
    if ([11, 34, 39].includes(page))
      apiClient
        .device()
        .then((d) => {
          if (live) setDevice(d);
        })
        .catch(fail);
    if ([4, 21, 28, 38, 58].includes(page) && selected)
      apiClient
        .listWorkflows({ conversation_id: selected })
        .then(async (list) => {
          if (!live) return;
          if ([21, 28].includes(page) && runId)
            list = [...list].sort(
              (a, b) => Number(b.id === runId) - Number(a.id === runId),
            );
          setJobs(list);
          if ([4, 21, 28].includes(page) && list[0]) {
            const run = await apiClient.getWorkflow(list[0].id);
            if (live) setDetail(run);
          }
          if (page === 28 && list[0]?.final_report_message_id) {
            const lines = await apiClient.listMessages(selected);
            if (live)
              setReport(
                lines.find((m) => m.id === list[0].final_report_message_id)
                  ?.content ?? "",
              );
          }
        })
        .catch(fail)
        .finally(() => {
          if (live) setReady(true);
        });
    return () => {
      live = false;
    };
  }, [page, selected, runId]);
  async function save(work: () => Promise<void>) {
    setBusy(true);
    setNotice("");
    try {
      await work();
      setNotice("Tersimpan.");
    } catch (e) {
      setNotice(String(e));
    } finally {
      setBusy(false);
    }
  }
  function update(fields: Parameters<typeof apiClient.updateConversation>[1]) {
    if (!current) return;
    void save(async () => {
      const saved = await apiClient.updateConversation(current.id, {
        expected_updated_at: current.updated_at,
        ...fields,
      });
      useAppStore.setState((s) => ({
        conversations: s.conversations.map((c) =>
          c.id === saved.id ? saved : c,
        ),
      }));
      if (saved.archived) go(26);
    });
  }
  const line = (name: string, value: string, to?: number) => (
    <div className="line" key={name}>
      <div className="fill">
        <b>{name}</b>
        <br />
        <small>{value}</small>
      </div>
      {to != null && to !== page && <Link id={to} />}
    </div>
  );
  const hardware = device
    ? [
        device.ram && Math.round(device.ram / 2 ** 30) + " GB RAM",
        ...device.gpus.map((g) => g.name + " / " + g.total + " MiB"),
        Math.floor(device.free_disk / 2 ** 30) + " GB tersedia",
      ]
        .filter(Boolean)
        .join(" · ")
    : "Memeriksa perangkat…";
  const job = jobs[0];
  function body() {
    if (page === 58)
      return (
        <>
          <div className="row">
            <h1>Riwayat proses</h1>
            <div className="fill" />
            <Link id={24} label="Audit" />
          </div>
          <div className="box">
            {jobs.map((w) => (
              <div className="line" key={w.id}>
                <div className="fill">
                  <b>
                    RUN {w.id.slice(0, 8)} · {w.title}
                  </b>
                  <br />
                  <small>
                    {current?.title} · {w.status}
                  </small>
                </div>
                <button
                  onClick={() => {
                    const s = useAppStore.getState();
                    s.setSelectedWorkflowId(w.id);
                    s.setSelectedTaskId(null);
                    go(w.final_report_message_id ? 28 : 21);
                  }}
                >
                  {w.final_report_message_id ? "Laporan" : "Detail"}
                </button>
              </div>
            ))}
            {!jobs.length && (
              <p>
                {selected && !ready
                  ? "Memuat…"
                  : "Belum ada proses di percakapan ini."}
              </p>
            )}
          </div>
        </>
      );
    if (page === 21) {
      const task = detail?.tasks.find((t) => t.id === taskId);
      const head = (
        <div className="row">
          <h1>Detail tugas</h1>
          <div className="fill" />
          <Link id={4} label="Semua tugas" />
        </div>
      );
      if (!detail || !task)
        return (
          <>
            {head}
            <p>{ready ? "Tugas tidak ditemukan." : "Memuat…"}</p>
          </>
        );
      const run = detail;
      const deps = task.depends_on_task_ids.map((id) =>
        run.tasks.find((t) => t.id === id),
      );
      const retry =
        ["failed", "cancelled"].includes(task.status) &&
        deps.every((t) => t?.status === "completed") &&
        !["running", "planning"].includes(run.status);
      const cancel = [
        "draft",
        "ready",
        "queued",
        "running",
        "waiting_dependency",
      ].includes(task.status);
      function act(request: () => Promise<WorkflowDetail>) {
        void save(async () => {
          const updated = await request();
          setDetail(updated);
          useAppStore.getState().upsertWorkflow(updated);
        });
      }
      return (
        <>
          {head}
          <div className="hero">
            <Wave />
            <em>
              TUGAS {task.task_key} / RUN {run.id.slice(0, 8)}
            </em>
            <h1>
              {task.title} · {task.assigned_agent_name}
            </h1>
            <p>{task.description}</p>
            <Link id={18} />
          </div>
          <div className="split">
            <div className="box">
              <h2>Detail</h2>
              {line("Prasyarat", deps.map((t) => t?.title).join(", ") || "—")}
              {line("Kriteria", task.acceptance_criteria.join(" · ") || "—")}
              {line("Hasil", task.output_summary || task.error || "—")}
              {task.output_artifact && (
                <details>
                  <summary>Artefak</summary>
                  <pre style={{ whiteSpace: "pre-wrap" }}>
                    {JSON.stringify(task.output_artifact, null, 2)}
                  </pre>
                </details>
              )}
            </div>
            <div className="box">
              <h2>Pemulihan</h2>
              <p>Checkpoint #{run.latest_checkpoint?.step_number ?? "—"}</p>
              <p>
                Batas percobaan ulang　{task.retry_count} / {task.retry_limit}
              </p>
              <p>Status　{task.status}</p>
              <div className="row">
                <button
                  disabled={busy || !retry}
                  onClick={() =>
                    act(() => apiClient.retryTask(run.id, task.id))
                  }
                >
                  Coba lagi
                </button>
                <button
                  disabled={busy || !cancel}
                  onClick={() =>
                    act(() => apiClient.cancelTask(run.id, task.id))
                  }
                >
                  Batalkan
                </button>
                <button
                  disabled={busy || run.status !== "paused"}
                  onClick={() => act(() => apiClient.resumeWorkflow(run.id))}
                >
                  Lanjutkan
                </button>
              </div>
            </div>
          </div>
        </>
      );
    }
    if (page === 4)
      return (
        <>
          <Heading id={4} to={47} />
          <div className="hero">
            <Wave />
            <em>
              {job
                ? job.id.slice(0, 8) + " / " + (current?.title ?? "")
                : "ALUR KERJA"}
            </em>
            <h1>{job?.title ?? "Belum ada proses"}</h1>
            <p>
              {job?.status ??
                "Mulai tugas dari percakapan dengan menyebut dua agen."}
            </p>
            <div className="row">
              <Link id={0} />
              <Link id={58} label="Riwayat" />
              {job && (
                <button
                  onClick={() => {
                    useAppStore.getState().setSelectedWorkflowId(job.id);
                    go(28);
                  }}
                >
                  Laporan akhir
                </button>
              )}
            </div>
          </div>
          <div className="split">
            <div className="box">
              <h2>Dependensi</h2>
              {detail?.tasks.map((t) => (
                <div className="line" key={t.id}>
                  <div className="fill">
                    <b>{t.title}</b>
                    <br />
                    <small>
                      {t.assigned_agent_name} / {t.status}
                    </small>
                  </div>
                  <button
                    onClick={() => {
                      const s = useAppStore.getState();
                      s.setSelectedWorkflowId(detail.id);
                      s.setSelectedTaskId(t.id);
                      go(21);
                    }}
                  >
                    Tinjau
                  </button>
                </div>
              ))}
              {!detail?.tasks.length && <p>Belum ada tugas.</p>}
            </div>
            <div className="box">
              <h2>Proses</h2>
              {jobs.map((w) => (
                <div key={w.id} className="line">
                  <div className="fill">
                    <b>{w.title}</b>
                    <br />
                    <small>{w.status}</small>
                  </div>
                  <button
                    onClick={() => {
                      useAppStore.getState().setSelectedTaskId(null);
                      useAppStore.getState().setSelectedWorkflowId(w.id);
                      go(21);
                    }}
                  >
                    Buka
                  </button>
                </div>
              ))}
              <Link id={38} />
            </div>
          </div>
        </>
      );
    if (page === 16 && agent)
      return (
        <>
          <Heading id={16} to={1} />
          <div className="hero">
            <Wave />
            <h1>{agent.display_name}</h1>
            <p>{agent.description}</p>
            <button
              className="cta"
              disabled={!agent.enabled}
              onClick={() => {
                sessionStorage.setItem("kiln.member", agent.id);
                go(12);
              }}
            >
              Tambahkan ke grup
            </button>
          </div>
          <div className="pair">
            <div className="box">
              <h2>Konfigurasi</h2>
              {line(
                "Model",
                agent.model_preferences
                  .map((m) => m.model_name)
                  .filter(Boolean)
                  .join(", ") || "Otomatis",
                45,
              )}
              {line("Peran", agent.role)}
              {line("Status", agent.enabled ? "Aktif" : "Nonaktif")}
            </div>
            <div className="box">
              <h2>Aktivitas</h2>
              {line("Proses", String(agent.total_runs), 58)}
              <div className="row">
                <Link id={31} />
                <button
                  onClick={() => {
                    sessionStorage.setItem("kiln.edit", agent.id);
                    go(15);
                  }}
                >
                  Edit agen
                </button>
              </div>
            </div>
          </div>
        </>
      );
    if (page === 11 || page === 34)
      return (
        <>
          <Heading id={page} to={page === 11 ? 34 : 23} />
          <div className="hero">
            <Wave />
            <em>
              {page === 11 ? "SELAMAT DATANG / KILN CREW" : "PERANGKAT LOKAL"}
            </em>
            <h1>{page === 11 ? "Di mana AI bekerja?" : device?.cpu}</h1>
            <p>{hardware}</p>
            {page === 11 && (
              <div className="row">
                {(["local", "hybrid", "cloud"] as const).map((m) => (
                  <button
                    key={m}
                    onClick={() => setMode(m)}
                    className={mode === m ? "cta" : ""}
                  >
                    {m === "local"
                      ? "Lokal"
                      : m === "hybrid"
                        ? "Hybrid"
                        : "Cloud"}
                  </button>
                ))}
              </div>
            )}
          </div>
          <div className="pair">
            <div className="box">
              <h2>Perangkat</h2>
              {line("Ollama", models?.connected ? "Terhubung" : "Offline", 43)}
              {line("Profil", settings?.resource_mode ?? "—", 9)}
              {line("Sistem", device?.os ?? "—")}
            </div>
            <div className="box">
              <h2>Penyedia</h2>
              {line(
                "Model lokal",
                models?.models.map((m) => m.name).join(", ") || "Belum ada",
                39,
              )}
              {line("Cloud", "Izin per permintaan", 33)}
              {page === 11 && (
                <button
                  className="cta"
                  disabled={busy}
                  onClick={() =>
                    void save(async () => {
                      const updated = await apiClient.patchSettings({
                        ai_mode: mode,
                      });
                      useAppStore.getState().setSettings(updated);
                    })
                  }
                >
                  Simpan mode
                </button>
              )}
              <Link id={0} />
            </div>
          </div>
        </>
      );
    if (page === 28) {
      const duration =
        job?.finished_at && job.started_at
          ? Math.max(
              0,
              Math.round(
                (Date.parse(job.finished_at) - Date.parse(job.started_at)) /
                  1000,
              ),
            ) + " detik"
          : "—";
      return (
        <>
          <div className="row">
            <h1>Laporan akhir</h1>
            <div className="fill" />
            <Link id={58} label="Kembali" />
          </div>
          <div className="hero">
            <Wave />
            <em>
              {job
                ? "RUN " + job.id.slice(0, 8) + " / " + job.status
                : "LAPORAN"}
            </em>
            <h1>{job?.title ?? "Belum ada proses"}</h1>
            <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
              {report ||
                (!ready && selected
                  ? "Memuat…"
                  : "Belum ada laporan untuk proses ini.")}
            </pre>
          </div>
          <div className="split">
            <div className="box">
              <h2>Hasil</h2>
              {detail?.tasks.map((t) => (
                <div key={t.id} className="line">
                  <div className="fill">
                    <b>{t.title}</b>
                    <br />
                    <small>{t.output_summary || t.status}</small>
                  </div>
                  <button
                    onClick={() => {
                      const s = useAppStore.getState();
                      s.setSelectedWorkflowId(detail.id);
                      s.setSelectedTaskId(t.id);
                      go(21);
                    }}
                  >
                    Detail
                  </button>
                </div>
              ))}
            </div>
            <div className="box">
              <h2>Ringkasan</h2>
              {line("Tugas selesai", String(job?.task_counts.completed ?? 0))}
              {line("Durasi", duration)}
              {line(
                "Langkah",
                job ? job.current_step + " dari " + job.max_steps : "—",
              )}
            </div>
          </div>
        </>
      );
    }
    if (page === 64)
      return (
        <>
          <Heading id={64} to={0} />
          <div className="pair">
            {[
              [13, 14, 30, 60],
              [44, 45, 23, 56],
            ].map((items, i) => (
              <div className="box" key={i}>
                <h2>{i ? "Model" : "Grup"}</h2>
                {items.map((id) => (
                  <div className="line" key={id}>
                    <Link id={id} />
                  </div>
                ))}
              </div>
            ))}
          </div>
        </>
      );
    if (!current)
      return (
        <>
          <Heading id={page} to={26} />
          <div className="hero">
            <Wave />
            <h1>Pilih grup</h1>
            <p>Fitur ini memerlukan grup aktif.</p>
            <Link id={12} />
          </div>
        </>
      );
    return (
      <>
        <Heading id={page} to={page === 13 ? 14 : 13} />
        <div className="hero">
          <Wave />
          <em>
            {current.title.toUpperCase()} / {current.member_ids?.length} AGEN
          </em>
          <h1>
            {page === 38
              ? (job?.status ?? "Belum ada proses")
              : page === 30
                ? "Catatan grup"
                : (project?.name ?? current.title)}
          </h1>
          {page === 13 ? (
            <div className="row">
              <button
                disabled={busy}
                onClick={() => update({ pinned: !current?.pinned })}
              >
                {current.pinned ? "Lepas pin" : "Sematkan"}
              </button>
              <button
                disabled={busy}
                onClick={() => update({ archived: !current?.archived })}
              >
                {current.archived ? "Pulihkan" : "Arsipkan"}
              </button>
              <Link id={0} />
            </div>
          ) : (
            <Link id={page === 38 ? 4 : 0} />
          )}
        </div>
        <div className="pair">
          <div className="box">
            {page === 30 ? (
              <>
                <h2>Memori grup</h2>
                <textarea
                  aria-label="Memori grup"
                  style={{ width: "100%" }}
                  rows={6}
                  value={memory}
                  maxLength={2000}
                  onChange={(e) => setMemory(e.target.value)}
                />
                <p>Masuk ke konteks model untuk permintaan berikutnya.</p>
                <button
                  disabled={busy}
                  className="cta"
                  onClick={() => update({ group_memory: memory })}
                >
                  Simpan
                </button>
              </>
            ) : page === 38 ? (
              <>
                <h2>Batas proses berikutnya</h2>
                <input
                  type="number"
                  min={1}
                  max={48}
                  value={limit}
                  aria-label="Langkah"
                  onChange={(e) => setLimit(Number(e.target.value))}
                />
                <button
                  disabled={busy || limit < 1 || limit > 48}
                  onClick={() => update({ step_limit: limit })}
                >
                  Simpan
                </button>
                <p>
                  {job &&
                    job.current_step +
                      " / " +
                      job.max_steps +
                      " langkah proses terakhir"}
                </p>
              </>
            ) : (
              <>
                <h2>Anggota & model</h2>
                {agents
                  .filter((a) => current?.member_ids?.includes(a.id))
                  .map((a) =>
                    line(
                      a.display_name,
                      a.model_preferences[0]?.model_name ||
                        current?.default_model_name ||
                        "Otomatis",
                      45,
                    ),
                  )}
              </>
            )}
          </div>
          <div className="box">
            <h2>Kontrol grup</h2>
            {line("Memori", current.group_memory ? "Tersimpan" : "Kosong", 30)}
            {line("Langkah", String(current.step_limit ?? 12), 38)}
            {line("Proyek", project?.name ?? "Tanpa proyek", 2)}
          </div>
        </div>
      </>
    );
  }
  return (
    <main>
      {notice && <p role="status">{notice}</p>}
      {body()}
    </main>
  );
}
