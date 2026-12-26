import { go, useRouteNumber, Wave } from "./prism/Studio";
import { AgentNetwork } from "./AgentNetwork";
import { useEffect, useState } from "react";
import { Device } from "./SystemPanels";
import { apiClient } from "../lib/apiClient";
import { useAppStore } from "../stores/appStore";

export const panels = [
  "Pemakaian",
  "Persetujuan",
  "Log audit",
  "Pusat pemulihan",
  "Aktivitas agen",
  "Jaringan agen",
  "Notifikasi",
  "Monitor perangkat",
] as const;
type Panel = (typeof panels)[number];

async function snapshot(project: string | null, conversation: string | null) {
  const [usage, approvals, calls, workflows] = await Promise.all([
    apiClient.getUsageSummary(),
    apiClient.listApprovals({ project_id: project }),
    apiClient.listToolCalls({ project_id: project }),
    conversation
      ? apiClient.listWorkflows({ conversation_id: conversation })
      : Promise.resolve([]),
  ]);
  const detail = workflows.length
    ? await apiClient.getWorkflow(workflows[0].id)
    : null;
  return { usage, approvals, calls, workflows, detail };
}

export function Monitor() {
  const page = useRouteNumber();
  const panel: Panel =
    panels[
      (
        { 7: 1, 24: 2, 51: 3, 61: 4, 47: 5, 48: 6, 50: 7 } as Record<
          number,
          number
        >
      )[page] ?? 0
    ];
  const links: Record<number, [number, string]> = {
    7: [36, "Kebijakan"],
    24: [7, "Permintaan"],
    51: [25, "Status UI"],
    61: [47, "Graf"],
    47: [1, "Direktori"],
    50: [23, "Benchmark"],
  };
  const [revision, setRevision] = useState(0);
  const [problem, setProblem] = useState("");
  const [data, setData] = useState<Awaited<ReturnType<typeof snapshot>>>();
  const [busy, setBusy] = useState(false);
  const [read, setRead] = useState(
    () => new Set((window.localStorage?.getItem("kiln.read") || "").split(",")),
  );
  const id = useAppStore((s) => s.selectedConversationId);
  const group = useAppStore((s) => s.conversations.find((c) => c.id === id));
  const project = useAppStore((s) => s.selectedProjectId);
  const scope = group ? group.project_id : project;
  const refresh = () => setRevision((value) => value + 1);

  useEffect(() => {
    let live = true;
    setProblem("");
    setData(undefined);
    if (page === 50) return;
    snapshot(scope, id)
      .then((result) => {
        if (live) setData(result);
      })
      .catch(() => {
        if (live) setProblem("Gagal mengambil data monitor.");
      });
    return () => {
      live = false;
    };
  }, [scope, id, revision, page]);

  async function execute(action: () => Promise<unknown>) {
    if (busy) return;
    setBusy(true);
    try {
      await action();
      useAppStore.getState().bumpApprovalsVersion();
      refresh();
    } catch (err) {
      setProblem(err instanceof Error ? err.message : "Operasi gagal");
    } finally {
      setBusy(false);
    }
  }

  const notices = [
    ...(data?.approvals ?? [])
      .filter((a) => a.status === "pending")
      .map((a) => ({ id: a.id, label: a.summary, to: 7 })),
    ...(data?.workflows ?? [])
      .filter((w) => ["failed", "completed"].includes(w.status))
      .map((w) => ({
        id: w.id + w.status,
        label: w.title + " · " + w.status,
        to: w.status === "failed" ? 51 : 4,
      })),
  ];
  function mark(ids: string[]) {
    const next = new Set([...read, ...ids]);
    localStorage.setItem("kiln.read", [...next].slice(-500).join(","));
    setRead(next);
  }
  function body() {
    if (panel === "Monitor perangkat") return <Device />;
    if (!data) return problem ? null : <p role="status">Memuat…</p>;
    const { usage, approvals, calls, workflows, detail } = data;
    const events = detail?.agent_messages ?? [];
    switch (panel) {
      case "Pemakaian":
        return (
          <>
            <p>
              {usage.month_label} · {usage.total_requests} permintaan · USD{" "}
              {usage.current_month_cloud_spend_usd} /{" "}
              {usage.monthly_budget_usd ?? "tanpa batas bulanan"}
            </p>
            {usage.breakdown.map((row) => (
              <article
                className="box"
                key={row.provider + "/" + row.model_name}
              >
                <strong>
                  {row.provider} / {row.model_name}
                </strong>
                <p>
                  {row.request_count} permintaan · token masuk{" "}
                  {row.input_tokens ?? "—"} · keluar {row.output_tokens ?? "—"}
                </p>
                <p>
                  {row.cost_amount == null
                    ? "Biaya tidak tersedia"
                    : row.cost_currency + " " + row.cost_amount}
                </p>
              </article>
            ))}
          </>
        );
      case "Persetujuan":
        return (
          <>
            <div className="hero">
              <Wave />
              <em>
                {group?.title} /{" "}
                {approvals.filter((a) => a.status === "pending").length}{" "}
                PERMINTAAN
              </em>
              <h1>Perlu keputusanmu</h1>
              <p>Izin satu kali</p>
            </div>
            <div className="box">
              {approvals.length ? (
                approvals.map((a) => (
                  <article className="box" key={a.id}>
                    <h3>
                      {a.summary} · {a.status}
                    </h3>
                    <p>
                      Proyek {a.project_id ?? "—"} · Risiko {a.risk_level}
                    </p>
                    <pre className="max-h-72 overflow-auto whitespace-pre-wrap">
                      {a.preview_text}
                    </pre>
                    {a.status === "pending" && (
                      <>
                        <button
                          disabled={busy}
                          onClick={() =>
                            execute(() => apiClient.rejectToolAction(a.id))
                          }
                        >
                          Tolak
                        </button>
                        <button
                          disabled={busy}
                          onClick={() => {
                            if (
                              window.confirm(
                                "Izinkan tindakan ini?\n" + a.summary,
                              )
                            )
                              void execute(() =>
                                apiClient.approveToolAction(a.id),
                              );
                          }}
                        >
                          Izinkan sekali
                        </button>
                      </>
                    )}
                  </article>
                ))
              ) : (
                <p>Belum ada permintaan izin.</p>
              )}
              <div className="line">
                <b className="fill">Riwayat audit</b>
                <button onClick={() => go(24)}>Buka</button>
              </div>
            </div>
          </>
        );
      case "Log audit": {
        const records = [
          ...calls.map((c) => ({
            id: c.id,
            at: c.created_at,
            label: c.tool_name,
            status: c.status,
            note: (c.duration_ms ?? "-") + " ms / exit " + (c.exit_code ?? "-"),
          })),
          ...approvals.map((a) => ({
            id: a.id,
            at: a.decided_at || a.created_at,
            label: "Izin / " + a.action_type,
            status: a.status,
            note: "Risiko " + a.risk_level,
          })),
          ...workflows.map((w) => ({
            id: w.id,
            at: w.finished_at || w.created_at,
            label: "Proses / " + w.mode,
            status: w.status,
            note: "Langkah " + w.current_step + " / " + w.max_steps,
          })),
          ...events.map((e) => ({
            id: e.id,
            at: e.created_at,
            label: "Agen / " + e.message_type,
            status: e.recipient_label,
            note: e.sender_agent_name || "Sistem",
          })),
        ].sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
        return (
          <div className="box">
            {records.length ? (
              records.map((record) => (
                <article className="box" key={record.id}>
                  <strong>
                    {record.label} / {record.status}
                  </strong>
                  <p>
                    {new Date(record.at).toLocaleString()} / {record.note}
                  </p>
                  <code>{record.id}</code>
                </article>
              ))
            ) : (
              <p>Belum ada catatan audit.</p>
            )}
            <button
              disabled={!records.length}
              onClick={() => {
                const url = URL.createObjectURL(
                  new Blob([JSON.stringify(records, null, 2)], {
                    type: "application/json",
                  }),
                );
                const a = document.createElement("a");
                a.href = url;
                a.download = "kiln-audit.json";
                a.click();
                setTimeout(() => URL.revokeObjectURL(url), 1000);
              }}
            >
              Ekspor log
            </button>
          </div>
        );
      }
      case "Pusat pemulihan": {
        const paused = workflows.filter((w) => w.status === "paused");
        return (
          <div className="box">
            {(
              [
                [
                  "Model tidak termuat",
                  "RAM tidak cukup",
                  "Kurangi konteks",
                  34,
                ],
                ["Penyedia offline", "Simpan transkrip lokal", "Uji ulang", 33],
                ["Izin ditolak", "Periksa cakupan berkas", "Audit", 24],
                ["Patch konflik", "Sumber berubah", "Diff", 18],
                ["Batas proses", "Periksa langkah", "Anggaran", 38],
                ["Unduhan gagal", "Periksa integritas", "Pulihkan", 62],
              ] as const
            ).map(([label, note, action, to]) => (
              <div key={label} className="line">
                <div className="fill">
                  <b>{label}</b>
                  <br />
                  <small>{note}</small>
                </div>
                <button onClick={() => go(to)}>{action}</button>
              </div>
            ))}
            {paused.map((w) => (
              <article className="box" key={w.id}>
                <h3>
                  {w.title} · langkah {w.current_step}
                </h3>
                <button
                  disabled={busy}
                  onClick={() =>
                    execute(async () => {
                      const updated = await apiClient.resumeWorkflow(w.id);
                      useAppStore.getState().upsertWorkflow(updated);
                    })
                  }
                >
                  Lanjutkan
                </button>
              </article>
            ))}
          </div>
        );
      }
      case "Jaringan agen":
        return (
          <div className="box">
            <div className="row">
              <h2>{group?.title}</h2>
              <div className="fill" />
              <button onClick={() => go(61)}>Aktivitas agen</button>
              <button onClick={() => go(4)}>Tugas & proses</button>
            </div>
            <AgentNetwork key={detail?.id} events={events} />
          </div>
        );
      case "Aktivitas agen":
        return (
          <div className="box">
            {events.length ? (
              events.map((e) => (
                <article className="box" key={e.id}>
                  {new Date(e.created_at).toLocaleString()} ·{" "}
                  {e.sender_agent_name ?? "Sistem"} → {e.recipient_label} ·{" "}
                  {e.message_type}
                </article>
              ))
            ) : (
              <p>Belum ada pesan antaragen.</p>
            )}
          </div>
        );
      case "Notifikasi":
        return (
          <div className="box">
            {notices.length ? (
              notices.map((n) => (
                <div className="notice" key={n.id}>
                  <div className="line">
                    <b className="fill">{n.label}</b>
                    <button
                      onClick={() => {
                        mark([n.id]);
                        go(n.to);
                      }}
                    >
                      Buka
                    </button>
                    {read.has(n.id) ? (
                      <small>Sudah dibaca</small>
                    ) : (
                      <button
                        aria-label="Tandai dibaca"
                        onClick={() => mark([n.id])}
                      >
                        ✓
                      </button>
                    )}
                  </div>
                </div>
              ))
            ) : (
              <p>Tidak ada notifikasi.</p>
            )}
          </div>
        );
    }
  }
  const link = links[page];
  return (
    <main className="kiln-monitor">
      <div className="row">
        <h1>{panel}</h1>
        <div className="fill" />
        {link && (
          <button
            className={page === 50 ? "cta" : ""}
            onClick={() => go(link[0])}
          >
            {link[1]}
          </button>
        )}
        {page === 48 && (
          <button
            disabled={!notices.some((n) => !read.has(n.id))}
            onClick={() => mark(notices.map((n) => n.id))}
          >
            Tandai semua dibaca
          </button>
        )}
      </div>
      {problem && <p role="alert">{problem}</p>}
      {body()}
      {page !== 50 && page !== 51 && (
        <button onClick={refresh}>Segarkan</button>
      )}
      {problem && <button onClick={refresh}>Ulangi</button>}
    </main>
  );
}
