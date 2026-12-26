import { ApiRequestError, getBackendConfig } from "./apiClient";

export interface SseChatHandlers {
  onQueued?: (data: { job_id: string; message_id: string; position: number }) => void;
  onStarted?: (data: { job_id: string; message_id: string; model_name: string }) => void;
  onToken?: (data: { delta: string }) => void;
  onDone?: (data: {
    message_id: string;
    content: string;
    usage: {
      input_tokens: number | null;
      output_tokens: number | null;
      latency_ms: number | null;
      status: string;
    };
  }) => void;
  onCancelled?: (data: { message_id: string; partial_content: string }) => void;
  onError?: (data: { code: string; message: string; message_id: string }) => void;
}

export function parseSseChunks(onEvent: (eventName: string, data: unknown) => void) {
  let buffer = "";

  const dispatchFrame = (frame: string) => {
    const lines = frame.split(/\r?\n/);
    let eventName = "";
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (!eventName) return;
    const rawData = dataLines.join("\n");
    try {
      const parsed = rawData ? JSON.parse(rawData) : {};
      onEvent(eventName, parsed);
    } catch {
      onEvent("error", {
        code: "PARSE_ERROR",
        message: "Malformed SSE payload from backend.",
        message_id: "",
      });
    }
  };

  return {
    feed(chunk: string) {
      buffer += chunk;
      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        const frame = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        if (frame.trim()) {
          dispatchFrame(frame);
        }
        boundary = buffer.indexOf("\n\n");
      }
    },
    flush() {
      if (buffer.trim()) {
        dispatchFrame(buffer);
      }
      buffer = "";
    },
  };
}

export async function streamChatSSE(
  params: {
    conversationId: string;
    content?: string;
    retryAssistantMessageId?: string;
    agentId?: string | null;
    updateDefaultAgent?: boolean;
    modelName?: string;
    cloudConsent?: { provider_id: string; model_name: string; api_base: string | null; provider_type: string };
    temperature?: number;
    signal?: AbortSignal;
  },
  handlers: SseChatHandlers,
): Promise<void> {
  const cfg = await getBackendConfig();
  const body: Record<string, unknown> = {
    provider: "ollama",
  };
  if (params.cloudConsent) body.cloud_consent = params.cloudConsent;
  if (params.modelName) {
    body.model_name = params.modelName;
  }
  if (params.agentId) {
    body.agent_id = params.agentId;
  }
  if (params.updateDefaultAgent !== undefined) {
    body.update_default_agent = params.updateDefaultAgent;
  }
  if (params.content !== undefined) {
    body.content = params.content;
  }
  if (params.retryAssistantMessageId !== undefined) {
    body.retry_assistant_message_id = params.retryAssistantMessageId;
  }
  if (params.temperature !== undefined) {
    body.temperature = params.temperature;
  }

  const response = await fetch(
    `${cfg.baseUrl}/api/v1/conversations/${encodeURIComponent(params.conversationId)}/chat/stream`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Kiln-Token": cfg.token,
      },
      body: JSON.stringify(body),
      signal: params.signal,
    },
  );

  if (!response.ok) {
    const text = await response.text();
    let msg = `Chat stream failed with HTTP ${response.status}.`;
    try {
      const parsed = JSON.parse(text);
      if (parsed?.error?.message) msg = parsed.error.message;
    } catch {
      // keep fallback message
    }
    throw new ApiRequestError("STREAM_HTTP_ERROR", msg, response.status);
  }

  if (!response.body) {
    throw new ApiRequestError("STREAM_EMPTY", "Backend returned empty stream body.", 500);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const parser = parseSseChunks((event, data) => {
    switch (event) {
      case "job_queued":
        handlers.onQueued?.(data as { job_id: string; message_id: string; position: number });
        break;
      case "job_started":
        handlers.onStarted?.(data as { job_id: string; message_id: string; model_name: string });
        break;
      case "token":
        handlers.onToken?.(data as { delta: string });
        break;
      case "done":
        handlers.onDone?.(
          data as {
            message_id: string;
            content: string;
            usage: {
              input_tokens: number | null;
              output_tokens: number | null;
              latency_ms: number | null;
              status: string;
            };
          },
        );
        break;
      case "cancelled":
        handlers.onCancelled?.(data as { message_id: string; partial_content: string });
        break;
      case "error":
        handlers.onError?.(data as { code: string; message: string; message_id: string });
        break;
      default:
        break;
    }
  });

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      parser.feed(decoder.decode(value, { stream: true }));
    }
    parser.flush();
  } finally {
    reader.releaseLock();
  }
}

export async function streamWorkflowSSE(
  workflowId: string,
  onEvent: (eventName: string, data: Record<string, unknown>) => void,
  signal?: AbortSignal,
): Promise<void> {
  const cfg = await getBackendConfig();
  const response = await fetch(
    `${cfg.baseUrl}/api/v1/workflows/${encodeURIComponent(workflowId)}/stream`,
    {
      method: "GET",
      headers: {
        "X-Kiln-Token": cfg.token,
      },
      signal,
    },
  );
  if (!response.ok || !response.body) {
    throw new ApiRequestError(
      "WORKFLOW_STREAM_ERROR",
      `Workflow stream failed with HTTP ${response.status}.`,
      response.status,
    );
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const parser = parseSseChunks((event, data) => {
    onEvent(event, (data ?? {}) as Record<string, unknown>);
  });
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      parser.feed(decoder.decode(value, { stream: true }));
    }
    parser.flush();
  } finally {
    reader.releaseLock();
  }
}
