import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Agent } from "../../types/api";
import { MentionPopover } from "./MentionPopover";

const sampleAgents: Agent[] = [
  {
    id: "ag-fe",
    name: "frontend-developer",
    display_name: "Frontend Developer",
    category: "development",
    role: "UI Specialist",
    description: null,
    avatar_key: "FE",
    system_prompt: "FE",
    prompt_version: 1,
    is_builtin: true,
    enabled: true,
    config: {
      temperature: 0.3,
      context_policy: { max_history_messages: 20, max_context_tokens: 4096 },
      memory_policy: { enabled: false, scope: "conversation" },
      tool_permissions: {
        read_files: true,
        write_files: false,
        run_terminal: false,
        git_read: true,
        git_write: false,
        run_tests: false,
      },
      workspace_permissions: { scope: "selected_project_only" },
      resource_class: "standard",
    },
    model_preferences: [],
    live_status: "idle",
    total_runs: 0,
    last_run_at: null,
    created_at: "2026-12-19T00:00:00Z",
    updated_at: "2026-12-19T00:00:00Z",
  },
  {
    id: "ag-disabled",
    name: "disabled-agent",
    display_name: "Disabled Agent",
    category: "custom",
    role: "Off",
    description: null,
    avatar_key: "DA",
    system_prompt: "Off",
    prompt_version: 1,
    is_builtin: false,
    enabled: false,
    config: {
      temperature: 0.3,
      context_policy: { max_history_messages: 20, max_context_tokens: 4096 },
      memory_policy: { enabled: false, scope: "conversation" },
      tool_permissions: {
        read_files: true,
        write_files: false,
        run_terminal: false,
        git_read: true,
        git_write: false,
        run_tests: false,
      },
      workspace_permissions: { scope: "selected_project_only" },
      resource_class: "standard",
    },
    model_preferences: [],
    live_status: "idle",
    total_runs: 0,
    last_run_at: null,
    created_at: "2026-12-19T00:00:00Z",
    updated_at: "2026-12-19T00:00:00Z",
  },
];

describe("MentionPopover", () => {
  it("lists @all and enabled agents, hides disabled agents, and triggers onSelect", () => {
    const onSelect = vi.fn();
    render(
      <MentionPopover
        query=""
        agents={sampleAgents}
        activeIndex={0}
        onSelect={onSelect}
        onHoverIndex={vi.fn()}
      />,
    );

    expect(screen.getByRole("listbox", { name: /mention agent suggestions/i })).toBeInTheDocument();
    expect(screen.getByText("@all")).toBeInTheDocument();
    expect(screen.getByText("@frontend-developer")).toBeInTheDocument();
    expect(screen.queryByText("@disabled-agent")).not.toBeInTheDocument();

    fireEvent.mouseDown(screen.getByText("@frontend-developer"));
    expect(onSelect).toHaveBeenCalledWith(
      expect.objectContaining({ insertText: "@frontend-developer" }),
    );
  });
});
