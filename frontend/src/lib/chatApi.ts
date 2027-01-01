import { apiFetch, apiJson, jsonBody } from "./api";
import { describeRateLimit, type RateLimitBody } from "./rateLimit";
import { createSseParser } from "./sse";
import type {
  ChatError, ChatMessage, ConversationSummary, FinalEvent, MetaEvent, StoredMessage,
} from "./types";

export async function fetchConversations(cursor: string | null, limit = 30) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  const res = await apiJson<{ conversations: ConversationSummary[]; next_cursor: string | null }>(
    `/api/conversations?${params}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.data;
}

export async function fetchConversation(id: string) {
  const res = await apiJson<{ conversation: ConversationSummary; messages: StoredMessage[] }>(
    `/api/conversations/${encodeURIComponent(id)}`,
  );
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.data;
}

export async function patchConversation(id: string, body: { title?: string; archived?: boolean }) {
  const res = await apiJson<ConversationSummary>(`/api/conversations/${encodeURIComponent(id)}`, {
    method: "PATCH", ...jsonBody(body),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.data;
}

export async function deleteConversation(id: string) {
  const res = await apiFetch(`/api/conversations/${encodeURIComponent(id)}`, { method: "DELETE" });
  if (!res.ok && res.status !== 404) throw new Error(`HTTP ${res.status}`);
}

/** Turn what the server stored back into what the chat screen renders. */
export function storedToChat(messages: StoredMessage[]): ChatMessage[] {
  const out: ChatMessage[] = [];
  let lastQuestion: string | undefined;
  for (const m of messages) {
    if (m.role === "user") {
      lastQuestion = m.content;
      out.push({
        id: m.id, role: "user", content: m.content, rewrittenQuery: m.rewritten_query, queryId: m.query_id,
        sources: [], retrieval: null, gateway: null, partial: false, refused: false, status: "done",
      });
      continue;
    }
    const retrieval = m.route?.retrieval ?? null;
    out.push({
      id: m.id, role: "assistant", content: m.content, rewrittenQuery: out[out.length - 1]?.rewrittenQuery ?? null,
      queryId: m.query_id, sources: m.sources ?? [], retrieval, gateway: m.route?.gateway ?? null,
      partial: m.partial, refused: Boolean(retrieval?.refused), status: "done", question: lastQuestion,
    });
  }
  return out;
}

export interface StreamHandlers {
  onMeta: (event: MetaEvent) => void;
  onToken: (token: string) => void;
  onFinal: (event: FinalEvent) => void;
}

async function readError(resp: Response, isGuest: boolean): Promise<ChatError> {
  let body: (RateLimitBody & { detail?: string }) | null = null;
  try {
    body = await resp.json();
  } catch {
    // no JSON body
  }
  if (resp.status === 429) {
    return {
      kind: "rate_limited", message: describeRateLimit(body, isGuest),
      retryAfterS: body?.retry_after_s ?? Number(resp.headers.get("Retry-After") ?? 30), scope: body?.scope,
    };
  }
  if (resp.status === 503) return { kind: "http", message: "The service is busy right now. Please try again in a moment." };
  if (resp.status === 404) return { kind: "http", message: "This conversation no longer exists." };
  return { kind: "http", message: typeof body?.detail === "string" ? body.detail : `Request failed (${resp.status})` };
}

export class ChatStreamError extends Error {
  constructor(public info: ChatError) {
    super(info.message);
  }
}

export async function streamAnswer(
  opts: { question: string; domains: string[]; conversationId: string | null; signal: AbortSignal; isGuest: boolean },
  handlers: StreamHandlers,
): Promise<void> {
  const params = new URLSearchParams({ query: opts.question });
  if (opts.domains.length) params.set("domains", opts.domains.join(","));
  if (opts.conversationId) params.set("conversation_id", opts.conversationId);

  let resp: Response;
  try {
    resp = await apiFetch(`/api/chat/stream?${params}`, { signal: opts.signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ChatStreamError({ kind: "network", message: "Could not reach the server. Check your connection and retry." });
  }
  if (!resp.ok || !resp.body) throw new ChatStreamError(await readError(resp, opts.isGuest));

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  const parser = createSseParser();
  const handle = (events: ReturnType<typeof parser.push>) => {
    for (const event of events) {
      if ("type" in event && event.type === "meta") handlers.onMeta(event);
      else if ("done" in event && event.done) handlers.onFinal(event);
      else if ("token" in event && event.token) handlers.onToken(event.token);
    }
  };
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      handle(parser.push(decoder.decode(value, { stream: true })));
    }
    handle(parser.flush());
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ChatStreamError({ kind: "network", message: "The connection dropped while the answer was streaming." });
  }
}
