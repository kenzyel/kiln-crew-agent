import { describe, expect, it } from "vitest";
import { parseSseChunks } from "./sseClient";

describe("parseSseChunks", () => {
  it("parses multi-event SSE frames split across arbitrary chunk boundaries", () => {
    const received: Array<{ event: string; data: unknown }> = [];
    const parser = parseSseChunks((event, data) => {
      received.push({ event, data });
    });

    parser.feed('event: job_queued\ndata: {"job_id":"j1","message_id":"m1",');
    parser.feed('"position":1}\n\nevent: token\ndata: {"delta":"Hel');
    parser.feed('lo"}\n\nevent: done\ndata: {"message_id":"m1","content":"Hello","usage":{"input_tokens":5,"output_tokens":2,"latency_ms":100,"status":"completed"}}\n\n');

    expect(received).toHaveLength(3);
    expect(received[0]).toEqual({
      event: "job_queued",
      data: { job_id: "j1", message_id: "m1", position: 1 },
    });
    expect(received[1]).toEqual({
      event: "token",
      data: { delta: "Hello" },
    });
    expect(received[2].event).toBe("done");
  });
});
