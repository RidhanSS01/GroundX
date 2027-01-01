import { describe, expect, it } from "vitest";
import { createSseParser, parseSseBlock } from "./sse";

const token = (t: string) => `data: ${JSON.stringify({ token: t, done: false })}\n\n`;
const final = (extra: object = {}) =>
  `data: ${JSON.stringify({ token: "", done: true, query_id: "q1", ...extra })}\n\n`;

describe("SSE parser", () => {
  it("parses several events delivered in one chunk", () => {
    const parser = createSseParser();
    const events = parser.push(token("Hel") + token("lo") + final({ partial: false }));
    expect(events.map((e) => ("done" in e ? e.done : e.type))).toEqual([false, false, true]);
    expect(events[0]).toMatchObject({ token: "Hel" });
    expect(events[2]).toMatchObject({ query_id: "q1", partial: false });
  });

  it("buffers an event split across chunks at any position", () => {
    const stream = token("héllo wörld") + final();
    for (let cut = 1; cut < stream.length; cut++) {
      const parser = createSseParser();
      const events = [...parser.push(stream.slice(0, cut)), ...parser.push(stream.slice(cut))];
      expect(events.map((e) => ("done" in e ? e.done : e.type))).toEqual([false, true]);
      expect(events[0]).toMatchObject({ token: "héllo wörld" });
    }
  });

  it("handles CRLF line endings, including a CRLF split between chunks", () => {
    const parser = createSseParser();
    const raw = token("a").replace(/\n/g, "\r\n");
    const events = [...parser.push(raw.slice(0, raw.length - 3)), ...parser.push(raw.slice(raw.length - 3))];
    expect(events).toHaveLength(1);
    expect(events[0]).toMatchObject({ token: "a" });
  });

  it("skips malformed JSON, comments and events without a boolean done flag", () => {
    const parser = createSseParser();
    const events = parser.push(
      "data: {not json}\n\n: keep-alive\n\n" +
        `data: ${JSON.stringify({ token: "x" })}\n\n` +
        token("ok"),
    );
    expect(events).toHaveLength(1);
    expect(events[0]).toMatchObject({ token: "ok" });
  });

  it("does not emit an unterminated event until flush", () => {
    const parser = createSseParser();
    expect(parser.push(`data: ${JSON.stringify({ token: "late", done: false })}`)).toEqual([]);
    expect(parser.flush()).toEqual([{ token: "late", done: false }]);
    expect(parser.flush()).toEqual([]);
  });

  it("joins multi-line data fields", () => {
    const event = parseSseBlock('data: {"token":\ndata: "x","done":false}');
    expect(event).toEqual({ token: "x", done: false });
  });

  it("passes meta events through and still skips unknown shapes", () => {
    const parser = createSseParser();
    const meta = { type: "meta", conversation_id: "c1", query_id: "q1", rewritten_query: null };
    const events = parser.push(`data: ${JSON.stringify(meta)}\n\n` + `data: ${JSON.stringify({ type: "other" })}\n\n`);
    expect(events).toEqual([meta]);
  });
});
