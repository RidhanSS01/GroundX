import type { StreamEvent } from "./types";

export function parseSseBlock(block: string): StreamEvent | null {
  const dataLines = block
    .split("\n")
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice(5).replace(/^ /, ""));
  if (dataLines.length === 0) return null;
  try {
    const parsed: unknown = JSON.parse(dataLines.join("\n"));
    if (parsed !== null && typeof parsed === "object") {
      const event = parsed as { done?: unknown; type?: unknown };
      if (typeof event.done === "boolean" || event.type === "meta") return parsed as StreamEvent;
    }
  } catch {
    // malformed event: skip it rather than abort the stream
  }
  return null;
}

export function createSseParser() {
  let buffer = "";
  return {
    push(chunk: string): StreamEvent[] {
      buffer = (buffer + chunk).replace(/\r\n/g, "\n");
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() ?? "";
      const events: StreamEvent[] = [];
      for (const block of blocks) {
        const event = parseSseBlock(block);
        if (event) events.push(event);
      }
      return events;
    },
    flush(): StreamEvent[] {
      const rest = buffer.trim();
      buffer = "";
      const event = rest ? parseSseBlock(rest) : null;
      return event ? [event] : [];
    },
  };
}
