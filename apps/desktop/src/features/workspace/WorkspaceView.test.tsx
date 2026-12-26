import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import { WorkspaceView } from "./WorkspaceView";

describe("WorkspaceView", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useAppStore.setState({
      projects: [],
      selectedProjectId: null,
      pendingApprovals: [],
      approvalsVersion: 0,
    });
  });

  it("loads project files, opens file, approves pending patch, and runs detected tests", async () => {
    const user = userEvent.setup();
    const proj = {
      id: "proj-1",
      workspace_id: "ws-1",
      name: "Kiln Demo",
      root_path: "C:\\dev\\demo",
      description: null,
      created_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    };

    vi.spyOn(apiClient, "listProjects").mockResolvedValue([proj]);
    vi.spyOn(apiClient, "getProjectFileTree").mockResolvedValue([
      { name: "app.py", relative_path: "app.py", kind: "file", size_bytes: 12, children: null },
    ]);
    vi.spyOn(apiClient, "readProjectFile").mockResolvedValue({
      relative_path: "app.py",
      content: "x = 1\n",
      sha256: "sha-1",
      size_bytes: 6,
      modified_at: "2026-12-19T00:00:00Z",
    });
    vi.spyOn(apiClient, "listApprovals").mockResolvedValue([
      {
        id: "ap-1",
        tool_call_id: "tc-1",
        project_id: "proj-1",
        action_type: "file_write",
        summary: "Patch app.py",
        preview_text: "--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n",
        risk_level: "medium",
        status: "pending",
        decision_note: null,
        decided_at: null,
        created_at: "2026-12-19T00:00:00Z",
      },
    ]);
    vi.spyOn(apiClient, "listToolCalls").mockResolvedValue([]);
    vi.spyOn(apiClient, "getGitStatus").mockResolvedValue({
      is_git_repo: true,
      branch: "main",
      is_clean: true,
      changed_files: [],
    });
    vi.spyOn(apiClient, "detectProjectTests").mockResolvedValue([
      {
        id: "pytest:root",
        framework: "pytest",
        label: "pytest (root)",
        command: "pytest -q",
        cwd_rel: "",
      },
    ]);
    vi.spyOn(apiClient, "listFileChanges").mockResolvedValue([]);
    const approveSpy = vi.spyOn(apiClient, "approveToolAction").mockResolvedValue({
      approval: {
        id: "ap-1",
        tool_call_id: "tc-1",
        project_id: "proj-1",
        action_type: "file_write",
        summary: "Patch app.py",
        preview_text: "+x = 2",
        risk_level: "medium",
        status: "approved",
        decision_note: null,
        decided_at: "2026-12-19T00:01:00Z",
        created_at: "2026-12-19T00:00:00Z",
      },
      tool_call: {
        id: "tc-1",
        project_id: "proj-1",
        workflow_id: null,
        task_id: null,
        agent_run_id: null,
        agent_id: null,
        tool_name: "file_write",
        status: "completed",
        input: {},
        output: {},
        error: null,
        exit_code: null,
        duration_ms: null,
        started_at: null,
        finished_at: null,
        created_at: "2026-12-19T00:00:00Z",
        updated_at: "2026-12-19T00:01:00Z",
      },
    });
    const runTestsSpy = vi.spyOn(apiClient, "runProjectTests").mockResolvedValue({
      tool_call_id: "tc-test",
      runner_id: "pytest:root",
      command: "pytest -q",
      status: "passed",
      exit_code: 0,
      duration_ms: 42,
      stdout: "1 passed",
      stderr: "",
      truncated: false,
    });

    render(<WorkspaceView />);

    // Open file from tree
    const fileBtn = await screen.findByRole("button", { name: "app.py" });
    await user.click(fileBtn);
    expect(await screen.findByLabelText("Code editor for app.py")).toBeInTheDocument();

    // Approve pending patch
    expect(screen.getByText("+x = 2")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Approve$/i }));
    await waitFor(() => expect(approveSpy).toHaveBeenCalledWith("ap-1"));

    // Switch to Tests tab and run tests
    await user.click(screen.getByRole("tab", { name: /^Hasil tes$/i }));
    await user.click(await screen.findByRole("button", { name: /Run Tests/i }));
    await waitFor(() => expect(runTestsSpy).toHaveBeenCalledWith("proj-1", "pytest:root"));
    expect(await screen.findByText(/Tests passed \(exit 0\)/i)).toBeInTheDocument();
  });
});
