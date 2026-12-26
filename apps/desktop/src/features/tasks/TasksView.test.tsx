import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import type { WorkflowDetail } from "../../types/api";
import { TasksView } from "./TasksView";

const sampleWorkflow: WorkflowDetail = {
  id: "wf-1",
  project_id: null,
  conversation_id: "conv-1",
  trigger_message_id: "msg-1",
  manager_agent_id: "ag-mgr",
  mode: "manager_orchestrated",
  title: "Build Dashboard",
  goal: "@all build a dashboard",
  status: "paused",
  final_report_message_id: null,
  max_steps: 12,
  current_step: 2,
  task_counts: { total: 2, completed: 1, failed: 1 },
  error: null,
  started_at: "2026-12-19T12:00:00Z",
  finished_at: null,
  created_at: "2026-12-19T12:00:00Z",
  updated_at: "2026-12-19T12:01:00Z",
  plan: null,
  tasks: [
    {
      id: "task-1",
      workflow_id: "wf-1",
      project_id: null,
      task_key: "t1",
      title: "Create API",
      description: "Design endpoint",
      acceptance_criteria: ["Returns JSON"],
      assigned_agent_id: "ag-be",
      assigned_agent_name: "Backend Developer",
      assigned_agent_role: "Backend Engineer",
      status: "completed",
      priority: 10,
      depends_on_task_ids: [],
      output_summary: "API spec done",
      output_message_id: "msg-2",
      output_artifact: null,
      retry_count: 0,
      retry_limit: 1,
      timeout_sec: 120,
      error: null,
      started_at: "2026-12-19T12:00:05Z",
      finished_at: "2026-12-19T12:00:30Z",
      created_at: "2026-12-19T12:00:01Z",
      updated_at: "2026-12-19T12:00:30Z",
    },
    {
      id: "task-2",
      workflow_id: "wf-1",
      project_id: null,
      task_key: "t2",
      title: "Create UI",
      description: "Render dashboard",
      acceptance_criteria: ["Displays cards"],
      assigned_agent_id: "ag-fe",
      assigned_agent_name: "Frontend Developer",
      assigned_agent_role: "UI Specialist",
      status: "failed",
      priority: 20,
      depends_on_task_ids: ["task-1"],
      output_summary: null,
      output_message_id: null,
      output_artifact: null,
      retry_count: 1,
      retry_limit: 1,
      timeout_sec: 120,
      error: "Provider timeout",
      started_at: null,
      finished_at: null,
      created_at: "2026-12-19T12:00:01Z",
      updated_at: "2026-12-19T12:00:40Z",
    },
  ],
  agent_messages: [
    {
      id: "am-1",
      workflow_id: "wf-1",
      conversation_id: "conv-1",
      task_id: "task-1",
      sender_agent_id: "ag-be",
      sender_agent_name: "Backend Developer",
      sender_run_id: null,
      recipient_agent_id: null,
      recipient_label: "Team",
      recipient_type: "group",
      message_type: "result",
      payload: { task_key: "t1", summary: "API spec done" },
      created_at: "2026-12-19T12:00:30Z",
    },
  ],
  latest_checkpoint: {
    id: "cp-1",
    step_number: 2,
    node_name: "plan",
    created_at: "2026-12-19T12:00:02Z",
  },
};

describe("TasksView", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useAppStore.setState({
      selectedProjectId: null,
      workflowsById: {},
      selectedWorkflowId: null,
      selectedTaskId: null,
    });
  });

  it("renders workflow tasks, dependencies, agent log, and triggers resume and retry", async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, "listWorkflows").mockResolvedValue([sampleWorkflow]);
    vi.spyOn(apiClient, "getWorkflow").mockResolvedValue(sampleWorkflow);
    const resumeSpy = vi
      .spyOn(apiClient, "resumeWorkflow")
      .mockResolvedValue({ ...sampleWorkflow, status: "running" });
    const retrySpy = vi
      .spyOn(apiClient, "retryTask")
      .mockResolvedValue({ ...sampleWorkflow, status: "running" });

    render(<TasksView />);

    expect(await screen.findByText("Create API")).toBeInTheDocument();
    expect(screen.getByText("Depends on: t1")).toBeInTheDocument();
    expect(screen.getByText(/Backend Developer -> Team/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /^Resume$/i }));
    await waitFor(() => expect(resumeSpy).toHaveBeenCalledWith("wf-1"));

    // Reset to paused in store so Retry Task is visible
    useAppStore.getState().upsertWorkflow(sampleWorkflow);
    await user.click(await screen.findByRole("button", { name: /Retry Task/i }));
    await waitFor(() => expect(retrySpy).toHaveBeenCalledWith("wf-1", "task-2"));
  });
});
