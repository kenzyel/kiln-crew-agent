import { createPortal } from "react-dom";
import { Wave, go } from "../../app/prism/Studio";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Modal } from "../../components/Modal";
import { StateBlock } from "../../components/StateBlock";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import type { Project } from "../../types/api";

export function ProjectsView({ page = 2 }: { page?: number }) {
  const projects = useAppStore((s) => s.projects);
  const setProjects = useAppStore((s) => s.setProjects);
  const setSelectedProjectId = useAppStore((s) => s.setSelectedProjectId);
  const setActiveView = useAppStore((s) => s.setActiveView);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Project | null>(null);

  const [name, setName] = useState("");
  const [rootPath, setRootPath] = useState("");
  const [description, setDescription] = useState("");
  const [localOnly, setLocalOnly] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const loadProjects = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const items = await apiClient.listProjects();
      setProjects(items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load projects.");
    } finally {
      setLoading(false);
    }
  }, [setProjects]);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  const openCreateModal = () => {
    setEditing(null);
    setName("");
    setRootPath("");
    setDescription("");
    setLocalOnly(false);
    setFormError(null);
    setModalOpen(true);
  };

  const openEditModal = (project: Project) => {
    setEditing(project);
    setName(project.name);
    setRootPath(project.root_path);
    setDescription(project.description ?? "");
    setLocalOnly(Boolean(project.local_only));
    setFormError(null);
    setModalOpen(true);
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim() || !rootPath.trim()) {
      setFormError("Project name and root folder path are required.");
      return;
    }
    setSubmitting(true);
    setFormError(null);
    try {
      if (editing) {
        const updated = await apiClient.updateProject(editing.id, {
          name: name.trim(),
          root_path: rootPath.trim(),
          description: description.trim() || null,
          local_only: localOnly,
        });
        setProjects(projects.map((p) => (p.id === updated.id ? updated : p)));
      } else {
        const created = await apiClient.createProject({
          name: name.trim(),
          root_path: rootPath.trim(),
          description: description.trim() || null,
          local_only: localOnly,
        });
        setProjects([created, ...projects]);
      }
      setModalOpen(false);
      if (page === 17) go(2);
    } catch (err) {
      setFormError(
        err instanceof Error ? err.message : "Failed to save project.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (project: Project) => {
    try {
      await apiClient.deleteProject(project.id);
      setProjects(projects.filter((p) => p.id !== project.id));
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to delete project.",
      );
    }
  };

  const selected = useAppStore((s) => s.selectedProjectId);
  const groups = useAppStore((s) => s.conversations);
  const current = projects.find((p) => p.id === selected) ?? projects[0];
  const register = () =>
    document.getElementById("prism") ? go(17) : openCreateModal();
  function open(project: Project) {
    setSelectedProjectId(project.id);
    localStorage.setItem("kiln.lastProject", project.id);
    setActiveView("workspace");
  }
  return (
    <main>
      <div className="row">
        <h1>{page === 27 ? "Ringkasan proyek" : "Proyek"}</h1>
        <div className="fill" />
        <button className="cta" onClick={register}>
          &#xff0b; Buka / buat proyek
        </button>
      </div>
      {error ? (
        <StateBlock
          kind="error"
          title={error}
          description="Gagal membuka daftar proyek"
          actionLabel="Retry"
          onAction={loadProjects}
        />
      ) : (
        <>
          <div className="hero">
            <Wave />
            <em>{current ? "PROYEK AKTIF" : "RUANG KERJA"}</em>
            <h1>
              {loading
                ? "Memuat proyek"
                : (current?.name ?? "Belum ada proyek")}
            </h1>
            <p>
              {current
                ? groups.filter(
                    (g) =>
                      g.project_id === current.id &&
                      g.conversation_type === "group",
                  ).length + " grup terhubung"
                : "Buka folder lokal untuk mulai bekerja bersama agen."}
            </p>
            <button
              className="cta"
              onClick={() => (current ? open(current) : register())}
            >
              {current ? "Buka ruang kode" : "Buka folder"} &#8594;
            </button>
          </div>
          <div className="box">
            <div className="row">
              <h2>Folder kerja</h2>
              <div className="fill" />
            </div>
            {projects.map((project) => (
              <div key={project.id} className="line">
                <div className="fill">
                  <b>{project.name}</b>
                  <br />
                  <small>
                    {project.root_path} {project.local_only ? " / Lokal" : ""}
                  </small>
                </div>
                <button
                  onClick={() => {
                    setSelectedProjectId(project.id);
                    go(27);
                  }}
                >
                  Buka
                </button>
              </div>
            ))}
            {!current && (
              <small>Folder yang Anda buka akan muncul di sini.</small>
            )}
          </div>
          {current && page === 27 && (
            <div className="box">
              <p>{current.description || current.root_path}</p>
              <div className="row">
                <button
                  onClick={() => {
                    setSelectedProjectId(current.id);
                    go(0);
                  }}
                >
                  Percakapan
                </button>
                <button onClick={() => openEditModal(current)}>Edit</button>
                <button
                  onClick={() => {
                    if (confirm("Hapus proyek dari Kiln?"))
                      void handleDelete(current);
                  }}
                >
                  Hapus
                </button>
              </div>
            </div>
          )}
        </>
      )}
      {createPortal(
        <Modal
          open={modalOpen}
          title={editing ? "Edit Project" : "New Project"}
          onClose={() => {
            setModalOpen(false);
            if (page === 17) go(2);
          }}
        >
          <form
            onSubmit={(e) => void handleSubmit(e)}
            className="flex flex-col gap-3.5"
          >
            <div>
              <label
                htmlFor="proj-name"
                className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
              >
                Project Name
              </label>
              <input
                id="proj-name"
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Kiln Core"
                className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-[13px] text-[var(--text-primary)]"
                required
              />
            </div>
            <div>
              <label
                htmlFor="proj-root"
                className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
              >
                Root Folder Path
              </label>
              <input
                id="proj-root"
                type="text"
                value={rootPath}
                onChange={(e) => setRootPath(e.target.value)}
                placeholder="C:\dev\my-project"
                className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[13px] text-[var(--text-primary)]"
                required
              />
            </div>
            <div>
              <label
                htmlFor="proj-desc"
                className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
              >
                Description
              </label>
              <textarea
                id="proj-desc"
                rows={3}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Optional short note about this project."
                className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-[13px] text-[var(--text-primary)]"
              />
            </div>
            <div className="flex items-start gap-2.5">
              <input
                id="proj-local-only"
                type="checkbox"
                checked={localOnly}
                onChange={(e) => setLocalOnly(e.target.checked)}
                className="mt-1 h-4 w-4 accent-[var(--accent-ember)]"
              />
              <label
                htmlFor="proj-local-only"
                className="text-[12.5px] text-[var(--text-secondary)]"
              >
                Local-Only privacy policy (blocks all cloud routing and cloud
                fallback for this project).
              </label>
            </div>
            {formError && (
              <p
                role="alert"
                className="text-[12px] text-[var(--status-error)]"
              >
                {formError}
              </p>
            )}
            <div className="mt-2 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded-[6px] border border-[var(--border-subtle)] px-3.5 py-2 text-[13px] text-[var(--text-secondary)]"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="rounded-[6px] bg-[var(--accent-ember)] px-4 py-2 text-[13px] font-semibold text-[#121110] hover:bg-[var(--accent-ember-hover)]"
              >
                {editing ? "Save Changes" : "Create Project"}
              </button>
            </div>
          </form>
        </Modal>,
        document.body,
      )}
    </main>
  );
}
