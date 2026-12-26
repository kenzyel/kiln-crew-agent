import { GroupMenu } from "./GroupMenu";
import { useEffect, useState } from "react";
import { useAppStore } from "../../stores/appStore";
import { apiClient } from "../../lib/apiClient";
import { go, Wave } from "./Studio";
import type { Agent, UsageSummary } from "../../types/api";

export function Directory() {
  const agents = useAppStore((s) => s.agents);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const list = agents.filter(
    (a) =>
      (!category || a.category === category) &&
      (a.display_name + " " + a.role + " " + a.name)
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  async function toggle(a: Agent) {
    setBusy(true);
    setError("");
    try {
      const updated = await apiClient.updateAgent(a.id, {
        enabled: !a.enabled,
      });
      useAppStore.setState((s) => ({
        agents: s.agents.map((v) => (v.id === updated.id ? updated : v)),
        selectedAgentId:
          !updated.enabled && s.selectedAgentId === a.id
            ? null
            : s.selectedAgentId,
      }));
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main>
      <div className="row">
        <h1>Direktori agen</h1>
        <div className="fill" />
        <button className="cta" onClick={() => go(15)}>
          ＋ Buat agen
        </button>
      </div>
      <div className="row">
        <div className="fill">
          <input
            style={{ width: "100%" }}
            aria-label="Cari agen"
            placeholder="Cari…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <select
          aria-label="Kategori"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
        >
          <option value="">Kategori</option>
          {[...new Set(agents.map((a) => a.category))].map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
        <span className="tag">
          {agents.filter((a) => a.is_builtin).length} bawaan
        </span>
      </div>
      {error && <p role="alert">{error}</p>}
      {!list.length && <p>Tidak ada agen yang cocok.</p>}
      <div className="grid">
        {list.map((a, i) => (
          <div className="box item" key={a.id}>
            <div className="row">
              <span
                className="avatar"
                style={{
                  color: ["#ff9453", "#bb92ff", "#69e3ce", "#92baff"][i % 4],
                }}
              >
                <svg viewBox="0 0 12 12" fill="currentColor">
                  <path d="M2 3H10V4H11V10H1V4H2Z M2 1h2v2h-2Z" />
                  <path fill="#161311" d="M3 5h2v2H3zM7 5h2v2H7zM3 8h4v1h-4z" />
                </svg>
              </span>
              <div className="fill">
                <b>{a.display_name}</b>
                <br />
                <small>{a.category}</small>
              </div>
              <button
                disabled={busy}
                className="plain"
                onClick={() => void toggle(a)}
              >
                {a.enabled ? "● Aktif" : "○ Nonaktif"}
              </button>
            </div>
            <p>{a.description || a.role}</p>
            <div className="row">
              <button
                onClick={() => {
                  sessionStorage.setItem("kiln.detail", a.id);
                  go(16);
                }}
              >
                Detail
              </button>
              <button
                disabled={!a.enabled}
                onClick={() => {
                  sessionStorage.setItem("kiln.member", a.id);
                  go(12);
                }}
              >
                + Grup
              </button>
            </div>
          </div>
        ))}
      </div>
    </main>
  );
}

export function Groups() {
  const groups = useAppStore((s) => s.conversations);
  const [filter, setFilter] = useState("Semua");
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    apiClient
      .listConversations()
      .then((v) => {
        if (live) useAppStore.getState().setConversations(v);
      })
      .catch((e) => {
        if (live) setError(String(e));
      });
    return () => {
      live = false;
    };
  }, []);
  const shown = groups.filter(
    (g) =>
      g.member_ids &&
      (filter === "Arsip"
        ? g.archived
        : !g.archived && (filter === "Semua" || g.pinned)),
  );
  shown.sort((a,b)=>Number(!!b.pinned)-Number(!!a.pinned));
  return (
    <main>
      <div className="row">
        <h1>Daftar grup</h1>
        <div className="fill" />
        <button className="cta" onClick={() => go(12)}>
          ＋ Grup baru
        </button>
      </div>
      <div className="row">
        {["Semua", "Pin", "Arsip"].map((k) => (
          <button
            key={k}
            className={filter === k ? "cta" : ""}
            onClick={() => setFilter(k)}
          >
            {k}
          </button>
        ))}
      </div>
      {error && <p role="alert">{error}</p>}
      <div className="box">
        {!shown.length && <p>Belum ada grup dalam daftar ini.</p>}
        {shown.map((g) => (
          <div className="line" key={g.id}>
            <span className="avatar">{g.title.slice(0, 2).toUpperCase()}</span>
            <div className="fill">
              <b>{g.pinned && "Pin / "}{g.title}</b>
              <br />
              <small>
                {g.member_ids?.length} agen ·{" "}
                {new Date(g.updated_at).toLocaleString("id-ID")}
              </small>
            </div>
            <button
              onClick={() => {
                const s = useAppStore.getState();
                s.setSelectedProjectId(g.project_id);
                s.setSelectedConversationId(g.id);
                go(g.archived ? 13 : 0);
              }}
            >
              {g.archived ? "Info grup" : "Buka"}
            </button>
            <GroupMenu group={g} />
          </div>
        ))}
      </div>
    </main>
  );
}

export function Usage() {
  const [data, setData] = useState<UsageSummary>();
  const [error, setError] = useState("");
  useEffect(() => {
    apiClient
      .getUsageSummary()
      .then(setData)
      .catch((e) => setError(String(e)));
  }, []);
  return (
    <main>
      <div className="row">
        <h1>Pemakaian</h1>
        <div className="fill" />
        <button onClick={() => go(38)}>Anggaran</button>
      </div>
      {error && <p role="alert">{error}</p>}
      {data && (
        <>
          <div className="grid">
            {[
              ["Permintaan", data.total_requests, data.month_label],
              [
                "Estimasi biaya",
                "USD " + data.current_month_cloud_spend_usd,
                "Cloud",
              ],
              ["Fallback", data.fallback_count, "Mode " + data.ai_mode],
            ].map(([label, value, note]) => (
              <div className="box" key={label}>
                <small>{label}</small>
                <h1>{value}</h1>
                <p>{note}</p>
              </div>
            ))}
          </div>
          <div className="split">
            <div className="box">
              <h2>Token per model</h2>
              {!data.breakdown.length && <p>Belum ada penggunaan tercatat.</p>}
              {data.breakdown.map((r) => (
                <div className="line" key={r.provider + r.model_name}>
                  <div className="fill">
                    <b>{r.model_name}</b>
                    <br />
                    <small>
                      {r.provider} · {r.request_count} permintaan
                    </small>
                  </div>
                  <span>
                    {r.input_tokens ?? "—"} masuk · {r.output_tokens ?? "—"}{" "}
                    keluar
                  </span>
                </div>
              ))}
            </div>
            <div className="box">
              <h2>Anggaran cloud</h2>
              <p>
                {data.monthly_budget_usd == null
                  ? "Tanpa batas bulanan"
                  : "USD " + data.monthly_budget_usd}
              </p>
              <button onClick={() => go(9)}>Pengaturan</button>
            </div>
          </div>
          <div className="row">
            <button onClick={() => go(34)}>Profil perangkat</button>
            <button onClick={() => go(23)}>Benchmark</button>
          </div>
        </>
      )}
    </main>
  );
}

export function About() {
  const [version, setVersion] = useState("");
  useEffect(() => {
    apiClient
      .getHealth()
      .then((h) => setVersion(h.version))
      .catch(() => setVersion("Offline"));
  }, []);
  return (
    <main>
      <div className="row">
        <h1>Tentang Kiln</h1>
      </div>
      <div className="hero">
        <Wave />
        <h1>Kiln Crew Agent</h1>
        <p>Kiln Prism · Pengujian internal</p>
      </div>
      <div className="pair">
        <div className="box">
          <h2>Versi aplikasi</h2>
          <div className="line">Backend {version}</div>
          <p>Windows · Tauri · React · FastAPI · SQLite</p>
          <button onClick={() => go(25)}>Status antarmuka</button>
        </div>
        <div className="box">
          <h2>Transparansi</h2>
          <p>
            Aplikasi dan aset Kiln bersifat privat. Komponen pihak ketiga
            mengikuti lisensi masing-masing.
          </p>
          <button onClick={() => go(35)}>Privasi & cadangan</button>
        </div>
      </div>
    </main>
  );
}
