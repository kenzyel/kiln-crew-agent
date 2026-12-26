import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { AgentMessageItem } from "../types/api";
import { AgentNetwork } from "./AgentNetwork";

function message(id: string, from: string, to: string): AgentMessageItem {
  return {
    id, workflow_id: "workflow", conversation_id: "group", task_id: null,
    sender_agent_id: from, sender_agent_name: from, sender_run_id: null,
    recipient_agent_id: to, recipient_label: to, recipient_type: "agent",
    message_type: "handoff", payload: {}, created_at: "2026-01-01T00:00:00Z",
  };
}

it("filters both incoming and outgoing messages and clears stale selections", () => {
  const { rerender } = render(<AgentNetwork events={[
    message("1", "manager", "writer"), message("2", "reviewer", "manager"),
    message("3", "writer", "reviewer")
  ]} />);
  expect(screen.getAllByRole("listitem")).toHaveLength(3);
  const manager = screen.getByRole("button", { name: "manager" });
  fireEvent.click(manager);
  expect(screen.getAllByRole("listitem")).toHaveLength(2);
  fireEvent.click(manager);
  expect(screen.getAllByRole("listitem")).toHaveLength(3);
  fireEvent.click(manager);
  rerender(<AgentNetwork events={[message("4", "a", "b")]} />);
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  rerender(<AgentNetwork events={[]} />);
  expect(screen.getByText("Belum ada hubungan tercatat.")).toBeTruthy();
});
