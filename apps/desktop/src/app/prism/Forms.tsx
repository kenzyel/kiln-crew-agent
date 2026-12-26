import { useEffect, useState } from "react";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import { AgentBuilderForm } from "../../features/agents/AgentBuilderForm";
import { Attachments } from "../../features/chat/Attachments";
import { go, Wave, pages } from "./Studio";

export function GroupForm({ editing }: { editing: boolean }) {
  const agents = useAppStore((s) => s.agents);
  const manager = agents.find((a) => a.enabled && a.name === "manager");
  const group = useAppStore((s) =>
    s.conversations.find(
      (c) => c.id === s.selectedConversationId && c.member_ids,
    ),
  );
  const projects = useAppStore((s) => s.projects);
  const models = useAppStore((s) => s.modelsState);
  const currentProject = useAppStore((s) => s.selectedProjectId);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const original = editing ? group : undefined;
  if (editing && !original)
    return (
      <main>
        <h1>Edit grup</h1>
        <div className="box">
          <button onClick={() => go(26)}>Pilih grup</button>
        </div>
      </main>
    );
  async function save(data: FormData) {
    if (!manager || busy) return;
    setBusy(true);
    setError("");
    try {
      const fields = {
        title: String(data.get("name")).trim(),
        member_ids: [manager.id, ...data.getAll("members").map(String)],
        default_model_name: String(data.get("model") || "") || null,
      };
      const saved = original
        ? await apiClient.updateConversation(original.id, {
            ...fields,
            step_limit: Number(data.get("limit")),
            group_memory: String(data.get("memory") || ""),
            expected_updated_at: original.updated_at,
          })
        : await apiClient.createConversation({
            ...fields,
            project_id: String(data.get("project") || "") || null,
            default_agent_id: manager.id,
          });
      useAppStore.setState((s) => ({
        conversations: [
          saved,
          ...s.conversations.filter((c) => c.id !== saved.id),
        ],
        modelByConversation: {
          ...s.modelByConversation,
          [saved.id]: saved.default_model_name || "",
        },
      }));
      const store = useAppStore.getState();
      store.setSelectedProjectId(saved.project_id);
      store.setSelectedConversationId(saved.id);
      sessionStorage.removeItem("kiln.member");
      go(0);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main>
      <form
        key={original?.id ?? "new"}
        onSubmit={(e) => {
          e.preventDefault();
          void save(new FormData(e.currentTarget));
        }}
      >
        <div className="row">
          <h1>{editing ? "Edit grup" : "Grup baru"}</h1>
          <div className="fill" />
          <button
            type="button"
            onClick={() => {
              sessionStorage.removeItem("kiln.member");
              go(editing ? 13 : 0);
            }}
          >
            Batal
          </button>
          <button
            className="cta"
            disabled={busy || !manager || original?.archived}
          >
            Simpan grup
          </button>
        </div>
        {error && <p role="alert">{error}</p>}
        <div className="pair">
          <div className="box form-fields">
            <h2>Identitas grup</h2>
            <label>
              Nama grup
              <input
                name="name"
                required
                maxLength={200}
                defaultValue={original?.title}
              />
            </label>
            <label>
              Proyek opsional
              <select
                name="project"
                disabled={editing}
                defaultValue={original?.project_id ?? currentProject ?? ""}
              >
                <option value="">Tanpa proyek</option>
                {projects.map((p) => (
                  <option value={p.id} key={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Koordinator
              <input
                readOnly
                value={
                  manager?.display_name ?? "Aktifkan Manager di direktori agen"
                }
              />
            </label>
            <h2>Anggota</h2>
            <div className="roster">
              {agents
                .filter((a) => a.id !== manager?.id && a.enabled)
                .map((a) => (
                  <label key={a.id}>
                    <input
                      type="checkbox"
                      name="members"
                      value={a.id}
                      defaultChecked={
                        original?.member_ids?.includes(a.id) ??
                        sessionStorage
                          .getItem("kiln.member")
                          ?.split(",")
                          .includes(a.id)
                      }
                    />{" "}
                    {a.display_name}
                  </label>
                ))}
            </div>
          </div>
          <div className="box form-fields">
            <h2>Kebijakan grup</h2>
            <label>
              Model lokal
              <select
                name="model"
                defaultValue={original?.default_model_name ?? ""}
              >
                <option value="">Otomatis</option>
                {original?.default_model_name &&
                  !models?.models.some(
                    (m) => m.name === original.default_model_name,
                  ) && <option>{original.default_model_name}</option>}
                {models?.models.map((m) => (
                  <option key={m.name}>{m.name}</option>
                ))}
              </select>
            </label>
            {original && (
              <>
                <label>
                  Batas langkah
                  <input
                    type="number"
                    name="limit"
                    min={1}
                    max={48}
                    required
                    defaultValue={original.step_limit}
                  />
                </label>
                <label>
                  Memori grup
                  <textarea
                    rows={6}
                    maxLength={2000}
                    name="memory"
                    defaultValue={original.group_memory}
                  />
                </label>
              </>
            )}
            <p>
              Persetujuan cloud diminta per pesan. Proyek lokal tetap diproses
              di perangkat.
            </p>
            <button type="button" onClick={() => go(7)}>
              Persetujuan
            </button>
          </div>
        </div>
      </form>
    </main>
  );
}

export function OpenProject() {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function save(data: FormData) {
    if (busy) return;
    setBusy(true);
    try {
      const item = await apiClient.createProject({
        name: String(data.get("name")).trim(),
        root_path: String(data.get("path")).trim(),
        description: String(data.get("description") || ""),
        local_only: data.has("local"),
      });
      useAppStore.setState((s) => ({
        projects: [item, ...s.projects],
        selectedProjectId: item.id,
      }));
      go(27);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main>
      <div className="row">
        <h1>Buka proyek</h1>
        <div className="fill" />
        <button onClick={() => go(2)}>Proyek</button>
      </div>
      <form
        className="pair"
        onSubmit={(e) => {
          e.preventDefault();
          void save(new FormData(e.currentTarget));
        }}
      >
        <div className="box form-fields">
          <h2>Folder lokal</h2>
          <label>
            Lokasi
            <input name="path" required placeholder="D:/Studio/proyek" />
          </label>
          <label>
            Nama
            <input name="name" maxLength={160} required />
          </label>
          <label>
            Deskripsi
            <textarea name="description" maxLength={2000} />
          </label>
          {error && <p role="alert">{error}</p>}
          <button disabled={busy} className="cta">
            Buka proyek
          </button>
        </div>
        <div className="box">
          <h2>Batas akses</h2>
          <div className="line">
            Baca berkas
            <div className="fill" />
            <small>Hanya proyek terikat</small>
          </div>
          <div className="line">
            Terminal dan patch
            <div className="fill" />
            <small>Minta izin</small>
          </div>
          <label>
            <input type="checkbox" name="local" defaultChecked /> Hanya gunakan
            model lokal
          </label>
        </div>
      </form>
    </main>
  );
}

export function Builder() {
  const agents = useAppStore((s) => s.agents);
  const [edit] = useState(() => sessionStorage.getItem("kiln.edit"));
  const agent = agents.find((a) => a.id === edit);
  const models = useAppStore((s) => s.modelsState);
  useEffect(() => {
    sessionStorage.removeItem("kiln.edit");
  }, []);
  return (
    <main>
      <div className="row">
        <h1>Agent Builder</h1>
        <div className="fill" />
        <button onClick={() => go(53)}>Katalog avatar</button>
        <button onClick={() => go(1)}>Direktori agen</button>
      </div>
      <div className="box builder">
        {edit && !agent ? (
          <p>Memuat agen…</p>
        ) : (
          <AgentBuilderForm
            mode={agent ? "edit" : "create"}
            agent={agent}
            availableModels={models?.models.map((m) => m.name) ?? []}
            onCancel={() => go(1)}
            onSubmit={async (payload) => {
              const { name, ...fields } = payload;
              const saved = agent
                ? await apiClient.updateAgent(agent.id, fields)
                : await apiClient.createAgent({ ...fields, name: name! });
              useAppStore.setState((s) => ({
                agents: [saved, ...s.agents.filter((a) => a.id !== saved.id)],
              }));
              sessionStorage.setItem("kiln.detail", saved.id);
              go(16);
            }}
          />
        )}
      </div>
    </main>
  );
}

export function Utility({ page }: { page: number }) {
  const agents = useAppStore((s) => s.agents);
  const id = useAppStore((s) => s.selectedConversationId);
  const group = useAppStore((s) => s.conversations.find((c) => c.id === id));
  const text = useAppStore((s) => s.draftsByConversation[id ?? "new"] ?? "");
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<
    Awaited<ReturnType<typeof apiClient.searchMessages>>
  >([]);
  const [error, setError] = useState("");
  useEffect(() => {
    setHits([]);
    setError("");
    if (query.trim().length < 2) return;
    const controller = new AbortController();
    const timer = setTimeout(
      () =>
        apiClient
          .searchMessages(query.trim(), null, controller.signal)
          .then((r) => {
            if (!controller.signal.aborted) setHits(r);
          })
          .catch(() => {
            if (!controller.signal.aborted) setError("Pencarian gagal.");
          }),
      250,
    );
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query]);
  if (page === 53)
    return (
      <main>
        <div className="row">
          <h1>Katalog avatar</h1>
          <div className="fill" />
          <button onClick={() => go(1)}>Direktori</button>
        </div>
        <div className="grid">
          {agents.map((a) => (
            <button
              className="box row"
              key={a.id}
              onClick={() => {
                sessionStorage.setItem("kiln.edit", a.id);
                go(15);
              }}
            >
              <span className="avatar">
                {a.avatar_key.slice(0, 2).toUpperCase()}
              </span>
              <b>{a.display_name}</b>
            </button>
          ))}
        </div>
      </main>
    );
  if (page === 60)
    return (
      <main>
        <div className="row">
          <h1>Pusat lampiran</h1>
          <div className="fill" />
          <button onClick={() => go(0)}>Chat</button>
        </div>
        <div className="box">
          <h2>Lampirkan berkas</h2>
          <Attachments
            destination={group?.title ?? "Percakapan baru"}
            prompt={text}
            onChange={(v) => {
              useAppStore.getState().setDraft(id, v);
              go(0);
            }}
          />
        </div>
      </main>
    );
  if (page === 32)
    return (
      <main>
        <div className="row">
          <h1>Grup kosong</h1>
          <div className="fill" />
        </div>
        <div className="hero">
          <Wave />
          <em>RUANG DISKUSI</em>
          <h1>Mulai dengan satu grup.</h1>
          <p>
            Pilih agen dan ajukan pertanyaan pertama.
            <br />
            Proyek bisa ditautkan nanti.
          </p>
          <button
            className="cta"
            onClick={() => {
              sessionStorage.removeItem("kiln.member");
              go(12);
            }}
          >
            ＋ Buat grup
          </button>
        </div>
        <div className="row">
          <h2>Contoh susunan tim</h2>
          <div className="fill" />
        </div>
        <div className="grid">
          {(
            [
              [
                "Studio desain",
                "Manager · UI Designer · UX Researcher",
                "#ff9453",
                /^(UI Designer|UX Researcher)$/i,
              ],
              [
                "Tim aplikasi",
                "Frontend · Backend · QA Tester",
                "#c39aff",
                /^(Frontend Developer|Backend Developer|QA Tester)$/i,
              ],
              [
                "Riset",
                "Technical Researcher · Writer",
                "#72dbbf",
                /^(Technical Researcher|Technical Writer)$/i,
              ],
            ] as const
          ).map(([title, names, color, pattern]) => {
            const ids = agents
              .filter((a) => a.enabled && pattern.test(a.display_name))
              .map((a) => a.id);
            return (
              <button
                className="box"
                key={title}
                style={{
                  textAlign: "left",
                  display: "block",
                  height: "auto",
                  whiteSpace: "normal",
                }}
                disabled={!ids.length}
                aria-label={"Pilih tim " + title}
                onClick={() => {
                  sessionStorage.setItem("kiln.member", ids.join(","));
                  go(12);
                }}
              >
                <span className="row">
                  <span className="avatar" style={{ color }} />
                  <b>{title}</b>
                </span>
                <hr />
                {names}
              </button>
            );
          })}
        </div>
      </main>
    );
  return (
    <main>
      <div className="row">
        <h1>Pencarian global</h1>
        <div className="fill" />
        <button onClick={() => go(0)}>Chat</button>
      </div>
      <div className="box">
        <input
          type="search"
          autoFocus
          style={{ width: "100%" }}
          placeholder="Cari layar dan perintah"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        {error && <p role="alert">{error}</p>}
        {hits.map((h) => (
          <div className="line" key={h.message}>
            <div className="fill">
              <b>{h.title}</b>
              <p>{h.snippet}</p>
            </div>
            <button
              onClick={() => {
                const s = useAppStore.getState();
                s.setSelectedProjectId(null);
                s.setSelectedConversationId(h.conversation);
                go(0);
                window.dispatchEvent(
                  new CustomEvent("kiln-jump", { detail: h.message }),
                );
              }}
            >
              Buka
            </button>
          </div>
        ))}
        {pages.map(
          (r, i) =>
            i !== 63 &&
            r.title.toLowerCase().includes(query.toLowerCase()) && (
              <div className="line" key={i}>
                <div className="fill">{r.title}</div>
                <button onClick={() => go(i)}>Buka</button>
              </div>
            ),
        )}
      </div>
    </main>
  );
}
