import { useEffect, useRef } from "react";
import { apiClient } from "../../lib/apiClient";
import { streamWorkflowSSE } from "../../lib/sseClient";
import { useAppStore } from "../../stores/appStore";
import type { WorkflowDetail } from "../../types/api";

const ACTIVE_STATUSES = new Set(["planning", "running"]);

export function useWorkflowStreamManager() {
  const workflowsById = useAppStore((s) => s.workflowsById);
  const upsertWorkflow = useAppStore((s) => s.upsertWorkflow);
  const appendTaskToken = useAppStore((s) => s.appendTaskToken);
  const clearTaskTokenStream = useAppStore((s) => s.clearTaskTokenStream);
  const setMessages = useAppStore((s) => s.setMessages);
  const setUsage = useAppStore((s) => s.setUsage);

  const controllersRef = useRef<Map<string, AbortController>>(new Map());
  const seqRef = useRef<Map<string, number>>(new Map());

  useEffect(() => {
    const activeIds = new Set(
      Object.values(workflowsById)
        .filter((wf) => ACTIVE_STATUSES.has(wf.status))
        .map((wf) => wf.id),
    );

    for (const [wfId, ctrl] of controllersRef.current.entries()) {
      if (!activeIds.has(wfId)) {
        ctrl.abort();
        controllersRef.current.delete(wfId);
      }
    }

    for (const wfId of activeIds) {
      if (controllersRef.current.has(wfId)) continue;
      const ctrl = new AbortController();
      controllersRef.current.set(wfId, ctrl);

      const refreshWorkflowAndChat = async (clearTaskId?: string, clearAllTasks = false) => {
        const nextSeq = (seqRef.current.get(wfId) ?? 0) + 1;
        seqRef.current.set(wfId, nextSeq);
        try {
          const detail = await apiClient.getWorkflow(wfId);
          if (seqRef.current.get(wfId) !== nextSeq) return;
          upsertWorkflow(detail);
          if (detail.conversation_id) {
            const [msgs, usage] = await Promise.all([
              apiClient.listMessages(detail.conversation_id),
              apiClient.getConversationUsage(detail.conversation_id),
            ]);
            if (seqRef.current.get(wfId) !== nextSeq) return;
            setMessages(detail.conversation_id, msgs);
            setUsage(detail.conversation_id, usage);
          }
          if (clearAllTasks) {
            clearTaskTokenStream(wfId);
          } else if (clearTaskId) {
            clearTaskTokenStream(wfId, clearTaskId);
          }
        } catch {
          // ignore transient refresh failure
        }
      };

      void (async () => {
        try {
          await streamWorkflowSSE(
            wfId,
            (eventName, data) => {
              if (eventName === "workflow_snapshot") {
                upsertWorkflow(data as unknown as WorkflowDetail);
                return;
              }
              if (eventName === "task_token") {
                const taskId = String(data.task_id ?? "");
                const delta = String(data.delta ?? "");
                if (taskId && delta) {
                  appendTaskToken(
                    wfId,
                    taskId,
                    {
                      workflowId: wfId,
                      taskId,
                      taskKey: String(data.task_key ?? "task"),
                      taskTitle: String(data.task_title ?? "Task"),
                      agentId: (data.agent_id as string | null) ?? null,
                      agentName: String(data.agent_name ?? "Agent"),
                      agentRole: String(data.agent_role ?? ""),
                      agentAvatar: String(data.agent_avatar ?? "AG"),
                    },
                    delta,
                  );
                }
                return;
              }
              if (eventName === "task_updated") {
                const status = String(data.status ?? "");
                const taskId = String(data.task_id ?? "");
                const shouldClear = Boolean(
                  taskId && ["completed", "failed", "cancelled"].includes(status),
                );
                void refreshWorkflowAndChat(shouldClear ? taskId : undefined);
                return;
              }
              if (
                eventName === "plan_created" ||
                eventName === "agent_message" ||
                eventName === "workflow_status" ||
                eventName === "workflow_completed" ||
                eventName === "workflow_paused" ||
                eventName === "workflow_cancelled" ||
                eventName === "workflow_failed"
              ) {
                const isTerminal = [
                  "workflow_completed",
                  "workflow_paused",
                  "workflow_cancelled",
                  "workflow_failed",
                ].includes(eventName);
                void refreshWorkflowAndChat(undefined, isTerminal);
              }
            },
            ctrl.signal,
          );
        } catch {
          // Stream closed or aborted
        } finally {
          controllersRef.current.delete(wfId);
          if (!ctrl.signal.aborted) {
            void refreshWorkflowAndChat(undefined, true);
          }
        }
      })();
    }
  }, [workflowsById, upsertWorkflow, appendTaskToken, clearTaskTokenStream, setMessages, setUsage]);

  useEffect(() => {
    const map = controllersRef.current;
    return () => {
      for (const ctrl of map.values()) {
        ctrl.abort();
      }
      map.clear();
    };
  }, []);
}
