import { useEffect, useState, useRef } from "react";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import { go } from "./Studio";
import type { AgentTestResult } from "../../types/api";

export function ModelTools({ page }: { page: 44 | 45 }) {
  const agents = useAppStore((s) => s.agents);
  const conversations = useAppStore((s) => s.conversations);
  const current = useAppStore((s) => s.selectedConversationId);
  const installed = useAppStore((s) => s.modelsState?.models);
  const selected = useAppStore((s) => s.selectedModel);
  const groups = conversations.filter((g) => g.member_ids && !g.archived);
  const [scope, setScope] = useState<"group" | "agent">(
    page === 44 ? "agent" : "group",
  );
  const [groupId, setGroup] = useState(current ?? "");
  const [agentId, setAgent] = useState("");
  const group = groups.find((g) => g.id === groupId) ?? groups[0];
  const enabled = agents.filter((a) => a.enabled);
  const agent =
    enabled.find((a) => a.id === agentId) ??
    enabled.find((a) => a.name === "manager") ??
    enabled[0];
  const [model, setModel] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [prompt, setPrompt] = useState("");
  const [reply, setReply] = useState<AgentTestResult>();
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  const assigned =
    scope === "group"
      ? group?.default_model_name
      : agent?.model_preferences.find((p) => p.priority === 1)?.model_name;
  useEffect(() => {
    const testModel = sessionStorage.getItem("kiln.test-model") || selected;
    setModel(
      page === 44
        ? (installed?.find((m) => m.name === testModel)?.name ??
            installed?.[0]?.name ??
            "")
        : (assigned ?? ""),
    );
    setReply(undefined);
  }, [agent?.id, group?.id, scope, page, selected, installed, assigned]);
  useEffect(() => setNotice(""), [agent?.id, group?.id, scope]);
  async function submit() {
    if (busy) return;
    setNotice("");
    setBusy(true);
    setReply(undefined);
    try {
      if (page === 44) {
        if (!agent || !model || !prompt.trim())
          throw Error("Pilih agen dan model, lalu isi pesan.");
        controller.current = new AbortController();
        const answer = await apiClient.testAgentPrompt(
          agent.id,
          { prompt: prompt.trim(), model_name: model },
          controller.current.signal,
        );
        setReply(answer);
        if (answer.error) setNotice(answer.error);
        return;
      }
      if (scope === "group") {
        if (!group) throw Error("Pilih grup terlebih dahulu.");
        const saved = await apiClient.updateConversation(group.id, {
          expected_updated_at: group.updated_at,
          default_model_name: model || null,
          default_model_provider: model ? "ollama" : null,
        });
        useAppStore.setState((s) => ({
          conversations: s.conversations.map((g) =>
            g.id === saved.id ? saved : g,
          ),
        }));
        if (current === saved.id)
          useAppStore
            .getState()
            .setSelectedModel(
              model || useAppStore.getState().settings?.default_model || "",
            );
      } else {
        if (!agent) throw Error("Pilih agen terlebih dahulu.");
        const saved = await apiClient.updateAgent(agent.id, {
          model_preferences: [
            { priority: 1, provider: "ollama", model_name: model || null },
            ...agent.model_preferences.filter((p) => p.priority !== 1),
          ],
        });
        useAppStore.setState((s) => ({
          agents: s.agents.map((a) => (a.id === saved.id ? saved : a)),
        }));
      }
      setNotice("Penugasan tersimpan.");
    } catch (e) {
      setNotice(
        controller.current?.signal.aborted
          ? "Pengujian dibatalkan."
          : String(e),
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <main>
      <div className="row">
        <h1>{page === 44 ? "Uji percakapan" : "Penugasan model"}</h1>
        <div className="fill" />
        <button onClick={() => go(page === 44 ? 43 : 36)}>
          {page === 44 ? "Model saya" : "Kebijakan"}
        </button>
      </div>
      <form
        className="pair form-fields"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <div className="box">
          <h2>{page === 44 ? "Model lokal" : "Penugasan"}</h2>
          {page === 45 && (
            <div className="row">
              <button
                type="button"
                disabled={busy}
                aria-pressed={scope === "group"}
                onClick={() => setScope("group")}
              >
                Grup
              </button>
              <button
                type="button"
                disabled={busy}
                aria-pressed={scope === "agent"}
                onClick={() => setScope("agent")}
              >
                Agen
              </button>
            </div>
          )}
          {scope === "group" ? (
            <label>
              Grup
              <select
                aria-label="Grup tujuan"
                disabled={busy}
                value={group?.id ?? ""}
                required
                onChange={(e) => setGroup(e.target.value)}
              >
                {groups.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.title}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <label>
              Agen
              <select
                aria-label="Agen tujuan"
                disabled={busy}
                value={agent?.id ?? ""}
                required
                onChange={(e) => setAgent(e.target.value)}
              >
                {enabled.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.display_name}
                  </option>
                ))}
              </select>
            </label>
          )}
          {scope === "group" && !group && (
            <button type="button" onClick={() => go(12)}>
              Buat grup
            </button>
          )}
          <label>
            Model
            <select
              aria-label="Model lokal"
              disabled={busy}
              value={model}
              required={page === 44}
              onChange={(e) => {
                setModel(e.target.value);
                setReply(undefined);
                setNotice("");
              }}
            >
              <option value="">
                {page === 44 ? "Pilih model" : "Otomatis"}
              </option>
              {installed?.map((m) => <option key={m.name}>{m.name}</option>)}
            </select>
          </label>
          {!installed?.length && (
            <button type="button" onClick={() => go(39)}>
              Model Hub
            </button>
          )}
          {page === 45 && (
            <p>
              {scope === "group"
                ? "Berlaku untuk grup yang dipilih."
                : "Berlaku untuk agen ini di semua grup. Model cadangan dipertahankan."}
            </p>
          )}
        </div>
        <div className="box">
          {page === 44 ? (
            <>
              <h2>Sandbox</h2>
              <label>
                Pesan uji
                <textarea
                  required
                  maxLength={2000}
                  rows={4}
                  disabled={busy}
                  value={prompt}
                  onChange={(e) => setPrompt(e.target.value)}
                />
              </label>
              {reply && (
                <div className="line">
                  <div className="fill">
                    <b>{reply.model_name}</b>
                    <p
                      style={{
                        whiteSpace: "pre-wrap",
                        overflowWrap: "anywhere",
                      }}
                    >
                      {reply.content}
                    </p>
                    <small>
                      {reply.latency_ms ?? "—"} ms ·{" "}
                      {reply.output_tokens ?? "—"} token keluar
                    </small>
                  </div>
                </div>
              )}
            </>
          ) : (
            <>
              <h2>Ringkasan</h2>
              <p>{scope === "group" ? group?.title : agent?.display_name}</p>
              <p style={{ overflowWrap: "anywhere" }}>{model || "Otomatis"}</p>
            </>
          )}
          {notice && <p role="status">{notice}</p>}
          <button
            type="submit"
            className="cta"
            disabled={
              busy ||
              !(scope === "group" ? group : agent) ||
              (!!model && !installed?.some((m) => m.name === model))
            }
          >
            {page === 44 ? "Kirim" : "Simpan penugasan"}
          </button>
          {busy && page === 44 && (
            <button type="button" onClick={() => controller.current?.abort()}>
              Hentikan
            </button>
          )}
        </div>
      </form>
    </main>
  );
}
