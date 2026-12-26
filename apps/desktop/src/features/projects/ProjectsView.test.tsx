import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import { ProjectsView } from "./ProjectsView";

vi.mock("../../lib/apiClient", () => ({
  apiClient: {
    listProjects: vi.fn(),
    createProject: vi.fn(),
    updateProject: vi.fn(),
    deleteProject: vi.fn(),
  },
}));

describe("ProjectsView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAppStore.setState({
      projects: [],
      selectedProjectId: null,
      activeView: "projects",
    });
  });

  it("shows empty state when there are no projects and creates a project", async () => {
    vi.mocked(apiClient.listProjects).mockResolvedValueOnce([]);
    vi.mocked(apiClient.createProject).mockResolvedValueOnce({
      id: "p1",
      workspace_id: "w1",
      name: "Kiln Core",
      root_path: "C:/dev/kiln-core",
      description: "Primary repo",
      created_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });

    const user = userEvent.setup();
    render(<ProjectsView />);

    expect(await screen.findByText(/Belum ada proyek/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /buat proyek/i }));
    await user.type(screen.getByLabelText(/Project Name/i), "Kiln Core");
    await user.type(screen.getByLabelText(/Root Folder Path/i), "C:/dev/kiln-core");
    await user.type(screen.getByLabelText(/Description/i), "Primary repo");
    await user.click(screen.getByRole("button", { name: /Create Project/i }));

    await waitFor(() => {
      expect(screen.getAllByText("Kiln Core")[0]).toBeInTheDocument();
    });
    expect(apiClient.createProject).toHaveBeenCalledWith({
      name: "Kiln Core",
      root_path: "C:/dev/kiln-core",
      description: "Primary repo",
      local_only: false,
    });
  });

  it("shows error state and retries loading projects", async () => {
    vi.mocked(apiClient.listProjects)
      .mockRejectedValueOnce(new Error("Backend offline"))
      .mockResolvedValueOnce([]);

    const user = userEvent.setup();
    render(<ProjectsView />);

    expect(await screen.findByText(/Backend offline/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Retry/i }));

    expect(await screen.findByText(/Belum ada proyek/i)).toBeInTheDocument();
  });
});
