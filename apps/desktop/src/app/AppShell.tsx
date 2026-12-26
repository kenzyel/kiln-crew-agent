import { ProviderPanels } from "./prism/ProviderPanels";
import { useEffect, useState, type ReactNode } from "react";
import { Modal } from "../components/Modal";
import { ServerPanel } from "./prism/ServerPanel";
import { Monitor } from "./Monitor";
import { Personalization } from "./Personalization";
import logo from "../../../../assets/logo-kiln-crew-agent.png";
import { apiClient } from "../lib/apiClient";
import { useAppStore } from "../stores/appStore";
import { ProjectsView } from "../features/projects/ProjectsView";
import { SettingsView } from "../features/settings/SettingsView";
import { useWorkflowStreamManager } from "../features/tasks/useWorkflowStreamManager";

import { GroupForm, OpenProject, Builder, Utility } from "./prism/Forms";
import { Details } from "./prism/Details";
import { ModelTools } from "./prism/ModelTools";
import { Directory, Groups, Usage, About } from "./prism/Boards";
import { Studio, go, usePage, pages } from "./prism/Studio";

interface AppShellProps {
  chatSlot?: ReactNode;
  workspaceSlot?: ReactNode;
  agentsSlot?: ReactNode;
  tasksSlot?: ReactNode;
  modelsSlot?: ReactNode;
  inspectorSlot?: ReactNode;
}

export function AppShell({
  chatSlot,
  workspaceSlot,
  agentsSlot,
  tasksSlot,
  modelsSlot,
  inspectorSlot,
}: AppShellProps) {
  useWorkflowStreamManager();
  const page = usePage();
  const activeView = useAppStore((s) => s.activeView);
  const selectedTask = useAppStore((s) => s.selectedTaskId);
  const setActiveView = useAppStore((s) => s.setActiveView);
  const [overlay, setOverlay] = useState(false);
  const inspectorOpen = overlay;
  const toggleInspector = () => setOverlay((v) => !v);
  useEffect(() => {
    const close = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOverlay(false);
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, []);
  const setWorkspaces = useAppStore((s) => s.setWorkspaces);
  const setProjects = useAppStore((s) => s.setProjects);
  const setSettings = useAppStore((s) => s.setSettings);
  const setModelsState = useAppStore((s) => s.setModelsState);
  const setAgents = useAppStore((s) => s.setAgents);

  const [setup, setSetup] = useState(() =>
    window.localStorage?.getItem("kiln.setup.v4") ? 0 : 1,
  );
  function finishSetup() {
    window.localStorage?.setItem("kiln.setup.v4", "done");
    setSetup(0);
  }
  const [booting, setBooting] = useState(true);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setFailed(false);
    const load = async <T,>(source: Promise<T>, commit: (data: T) => void) => {
      try {
        const data = await source;
        if (live) commit(data);
      } catch {
        if (live) setFailed(true);
      }
    };
    void load(apiClient.listModels(), setModelsState);
    void Promise.all([
      load(apiClient.listWorkspaces(), setWorkspaces),
      load(apiClient.listProjects(), setProjects),
      load(apiClient.getSettings(), setSettings),
      load(apiClient.listAgents(), setAgents),
      load(apiClient.listConversations(), (list) => {
        const s = useAppStore.getState();
        if (!s.selectedProjectId) s.setConversations(list);
        if (!s.selectedConversationId) {
          const saved = localStorage.getItem("kiln.conversation");
          const item = list.find((c) => c.id === saved && !c.archived);
          if (item) s.setSelectedConversationId(item.id);
        }
      }),
    ]).finally(() => {
      if (live) setBooting(false);
    });
    return () => {
      live = false;
    };
  }, [
    attempt,
    setWorkspaces,
    setProjects,
    setSettings,
    setModelsState,
    setAgents,
  ]);

  useEffect(() => {
    const target = (event: Event) =>
      setJump((event as CustomEvent<string>).detail);
    window.addEventListener("kiln-jump", target);
    return () => window.removeEventListener("kiln-jump", target);
  }, []);
  const [palette, setPalette] = useState(false);
  const [search, setSearch] = useState("");
  const [cursor, setCursor] = useState(0);
  const conversations = useAppStore((s) => s.conversations);
  const project = useAppStore((s) => s.selectedProjectId);
  const [hits, setHits] = useState<
    Awaited<ReturnType<typeof apiClient.searchMessages>>
  >([]);
  const [searchError, setSearchError] = useState(false);
  const [jump, setJump] = useState<string | null>(null);
  useEffect(() => {
    setHits([]);
    setSearchError(false);
    if (!palette || search.trim().length < 2) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const result = await apiClient.searchMessages(
          search.trim(),
          project,
          controller.signal,
        );
        if (!controller.signal.aborted) setHits(result);
      } catch {
        if (!controller.signal.aborted) setSearchError(true);
      }
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [palette, search, project]);
  useEffect(() => {
    if (!jump || palette || activeView !== "chat") return;
    const focus = () => {
      const target = document.getElementById("message-" + jump);
      if (target) {
        target.focus();
        target.scrollIntoView({ block: "center" });
        setJump(null);
      }
    };
    const observer = new MutationObserver(focus);
    observer.observe(document.body, { childList: true, subtree: true });
    focus();
    const timer = setTimeout(() => setJump(null), 5000);
    return () => {
      observer.disconnect();
      clearTimeout(timer);
    };
  }, [jump, activeView, palette]);
  const commands = [
    ...pages.map((item, id) => ({ label: item.title, run: () => go(id) })),
    ...conversations
      .filter((c) => !c.archived)
      .map((conversation) => ({
        label: conversation.title,
        run: () => {
          useAppStore.getState().setSelectedConversationId(conversation.id);
          go(0);
        },
      })),
  ].filter((item) =>
    item.label.toLowerCase().includes(search.trim().toLowerCase()),
  );
  for (const hit of hits) {
    if (!conversations.some((c) => c.id === hit.conversation && !c.archived))
      continue;
    commands.push({
      label: hit.title + " / " + hit.snippet,
      run: () => {
        useAppStore.getState().setSelectedConversationId(hit.conversation);
        go(0);
        setJump(hit.message);
      },
    });
  }
  const openPalette = () => {
    setSearch("");
    setCursor(0);
    setPalette(true);
  };
  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (!document.querySelector('[role="dialog"]')) openPalette();
      }
    };
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);
  return (
    <div className="prism-shell flex h-full w-full flex-col overflow-hidden text-[var(--text-primary)]">
      <Modal
        title="Cari halaman atau percakapan"
        open={palette}
        onClose={() => setPalette(false)}
      >
        <input
          autoFocus
          type="search"
          aria-label="Cari halaman atau percakapan"
          className="w-full rounded-lg border p-3"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
            setCursor(0);
          }}
          onKeyDown={(event) => {
            if (!commands.length || event.nativeEvent.isComposing) return;
            if (event.key === "Enter" && commands[cursor]) {
              event.preventDefault();
              commands[cursor].run();
              setPalette(false);
            }
            if (event.key === "ArrowUp" || event.key === "ArrowDown") {
              event.preventDefault();
              const step = event.key === "ArrowUp" ? -1 : 1;
              const next = (cursor + step + commands.length) % commands.length;
              setCursor(next);
              document
                .getElementById("command-" + next)
                ?.scrollIntoView({ block: "nearest" });
            }
          }}
        />
        <div className="mt-2 max-h-[45vh] overflow-auto">
          {searchError && <p role="alert">Pencarian pesan gagal.</p>}
          {!commands.length && <p>Tidak ada hasil</p>}
          {commands.map((item, i) => (
            <button
              key={i}
              id={"command-" + i}
              type="button"
              className={`block w-full truncate rounded-lg p-2 text-left ${cursor === i ? "prism-active" : ""}`}
              onClick={() => {
                item.run();
                setPalette(false);
              }}
            >
              {item.label}
            </button>
          ))}
        </div>
      </Modal>
      <Modal
        open={!!setup && !booting && !failed}
        title="Selamat datang di Kiln"
        onClose={finishSetup}
      >
        <div className="space-y-4">
          {setup === 1 ? (
            <>
              <p>
                Percakapan dan cadangan tersimpan di perangkat ini. Lampiran
                teks menjadi bagian dari pesan. Pencarian model mengirim kata
                kunci ke Hugging Face. Periksa tujuan dan biaya sebelum
                menyetujui cloud.
              </p>
              <p>
                Pilih cara menjalankan AI. Pengaturan baru berlaku setelah Anda
                menyimpannya.
              </p>
              <button
                className="block rounded-lg border p-3"
                onClick={() => setSetup(2)}
              >
                Lokal dengan Ollama
              </button>
              <button
                className="block rounded-lg border p-3"
                onClick={() => setSetup(3)}
              >
                Cloud atau hibrida
              </button>
              <button onClick={finishSetup}>Lewati penyiapan</button>
            </>
          ) : (
            <>
              {setup === 2 ? (
                <p>
                  Pasang dan jalankan Ollama di komputer ini. Jalankan{" "}
                  <code>ollama pull qwen2.5:0.5b</code> jika belum ada model.
                  Buka Models, periksa koneksi dan uji model. Pilih model utama
                  di Settings.
                </p>
              ) : (
                <p>
                  Tambahkan penyedia, kunci API dan model di Models. Atur
                  anggaran dan mode di Settings. Mode cloud dapat digunakan
                  tanpa Ollama. Proyek lokal tetap memerlukan model lokal.
                </p>
              )}
              <button onClick={() => setSetup(1)}>Kembali</button>
              <button
                className="prism-active ml-4 rounded-lg p-2"
                onClick={() => {
                  finishSetup();
                  setActiveView("models");
                }}
              >
                Buka Models
              </button>
            </>
          )}
        </div>
      </Modal>
      {booting && (
        <div
          role="status"
          className="flex items-center justify-center gap-3 p-2"
        >
          <img
            className="h-10 w-10 motion-safe:animate-pulse"
            src={logo}
            alt=""
          />
          Membuka ruang kerja Kiln
        </div>
      )}
      {failed && (
        <div role="alert" className="p-2 text-center">
          Sebagian data gagal dimuat.{" "}
          <button onClick={() => setAttempt((n) => n + 1)}>Coba lagi</button>
        </div>
      )}
      <Studio
        page={page}
        menu={openPalette}
        inspect={toggleInspector}
        project={
          page === 12 || page === 14 ? (
            <GroupForm key={page} editing={page === 14} />
          ) : page === 8 || page === 37 ? (
            <ServerPanel key={page} page={page} />
          ) : [5, 35, 36, 55].includes(page) ? (
            <ProviderPanels page={page} key={page} />
          ) : page === 44 || page === 45 ? (
            <ModelTools key={page} page={page} />
          ) : page === 15 ? (
            <Builder />
          ) : page === 17 ? (
            <OpenProject />
          ) : [32, 53, 60, 63].includes(page) ? (
            <Utility page={page} key={page} />
          ) : (page === 21 && selectedTask) ||
            [4, 11, 13, 16, 28, 30, 34, 38, 58, 64].includes(
              page,
            ) ? (
            <Details key={page} page={page} />
          ) : page === 1 ? (
            <Directory />
          ) : page === 26 ? (
            <Groups />
          ) : page === 6 ? (
            <Usage />
          ) : activeView === "monitor" ? (
            <Monitor key={page} />
          ) : page === 10 ? (
            <About />
          ) : activeView === "projects" ? (
            <ProjectsView page={page} />
          ) : undefined
        }
      >
        <main className="studio-native h-full min-w-0 overflow-auto">
          {activeView === "chat" &&
            (chatSlot ?? (
              <div className="p-6 text-[13px] text-[var(--text-secondary)]">
                Chat view loading...
              </div>
            ))}

          {activeView === "workspace" &&
            (workspaceSlot ?? (
              <div className="p-6 text-[13px] text-[var(--text-secondary)]">
                Workspace view loading...
              </div>
            ))}
          {activeView === "agents" &&
            (agentsSlot ?? (
              <div className="p-6 text-[13px] text-[var(--text-secondary)]">
                Agents view loading...
              </div>
            ))}
          {activeView === "tasks" &&
            (tasksSlot ?? (
              <div className="p-6 text-[13px] text-[var(--text-secondary)]">
                Tasks view loading...
              </div>
            ))}
          {activeView === "models" &&
            (modelsSlot ?? (
              <div className="p-6 text-[13px] text-[var(--text-secondary)]">
                Models view loading...
              </div>
            ))}

          {activeView === "personalization" && <Personalization />}
          {activeView === "settings" && <SettingsView />}
        </main>
      </Studio>

      {inspectorOpen && (
        <aside
          aria-label="Runtime inspector"
          className="absolute right-0 top-[72px] bottom-0 z-40 w-[min(320px,100vw)] overflow-y-auto border-l border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-xl"
        >
          <button className="float-right p-3" onClick={toggleInspector}>
            Tutup
          </button>
          {inspectorSlot ?? (
            <div className="p-4 text-[12px] text-[var(--text-muted)]">
              Runtime Inspector ready.
            </div>
          )}
        </aside>
      )}
    </div>
  );
}
