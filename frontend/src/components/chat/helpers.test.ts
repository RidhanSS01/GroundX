import { describe, expect, it } from "vitest";
import { storedToChat } from "@/lib/chatApi";
import type { ConversationSummary, StoredMessage } from "@/lib/types";
import { matchShortcut } from "./AppShell";
import { conversationIdFromPath } from "./ChatStore";
import { filterConversations } from "./ConversationList";

const key = (k: string, mods: Partial<Pick<KeyboardEvent, "metaKey" | "ctrlKey" | "shiftKey" | "altKey">> = {}) => ({
  key: k, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false, ...mods,
});

describe("matchShortcut", () => {
  it("Ctrl/Cmd+K opens the palette", () => {
    expect(matchShortcut(key("k", { ctrlKey: true }))).toBe("palette");
    expect(matchShortcut(key("K", { metaKey: true }))).toBe("palette");
  });
  it("Ctrl/Cmd+Shift+O starts a new chat", () => {
    expect(matchShortcut(key("O", { ctrlKey: true, shiftKey: true }))).toBe("new-chat");
    expect(matchShortcut(key("o", { metaKey: true, shiftKey: true }))).toBe("new-chat");
  });
  it("leaves everything else alone, including Cmd+N and plain keys", () => {
    expect(matchShortcut(key("n", { metaKey: true }))).toBeNull(); // reserved by browsers
    expect(matchShortcut(key("k"))).toBeNull();
    expect(matchShortcut(key("o", { ctrlKey: true }))).toBeNull();
    expect(matchShortcut(key("k", { ctrlKey: true, shiftKey: true }))).toBeNull();
    expect(matchShortcut(key("k", { ctrlKey: true, altKey: true }))).toBeNull();
  });
});

describe("conversationIdFromPath", () => {
  it("reads the id from /chat/<id> only", () => {
    expect(conversationIdFromPath("/chat/abc123")).toBe("abc123");
    expect(conversationIdFromPath("/chat/abc%20d")).toBe("abc d");
    expect(conversationIdFromPath("/chat")).toBeNull();
    expect(conversationIdFromPath("/chat/")).toBeNull();
    expect(conversationIdFromPath("/login")).toBeNull();
  });
});

describe("filterConversations", () => {
  const list = ["Redis eviction policies", "Kafka vs SQS ordering", "B-tree index vs BST"].map((title, i) => ({
    id: String(i), title, domains: null, created_at: "", updated_at: "", archived: false, message_count: 2,
  })) as ConversationSummary[];
  it("filters loaded titles case-insensitively", () => {
    expect(filterConversations(list, "KAFKA").map((c) => c.id)).toEqual(["1"]);
    expect(filterConversations(list, " vs ").map((c) => c.id)).toEqual(["1", "2"]);
    expect(filterConversations(list, "").length).toBe(3);
    expect(filterConversations(list, "zzz")).toEqual([]);
  });
});

describe("storedToChat", () => {
  const stored: StoredMessage[] = [
    { id: "u1", role: "user", content: "And its space complexity?", rewritten_query: "What is the space complexity of Bellman-Ford?", query_id: "q1", sources: [], route: null, partial: false, created_at: "" },
    { id: "a1", role: "assistant", content: "O(V). [1]", rewritten_query: null, query_id: "q1", sources: [{ source_file: "x.md", domain: "dsa" }], partial: false, created_at: "",
      route: { retrieval: { layer: "anchor", refused: false }, gateway: { query_type: "anchor", final_model: null } } },
    { id: "u2", role: "user", content: "weather?", rewritten_query: null, query_id: "q2", sources: [], route: null, partial: false, created_at: "" },
    { id: "a2", role: "assistant", content: "I don't have enough information.", rewritten_query: null, query_id: "q2", sources: [], partial: true, created_at: "",
      route: { retrieval: { layer: "full_search", refused: true } } },
  ];
  it("restores answers with their sources, route, rewritten question and flags", () => {
    const [u1, a1, , a2] = storedToChat(stored);
    expect(u1.rewrittenQuery).toBe("What is the space complexity of Bellman-Ford?");
    expect(a1.rewrittenQuery).toBe("What is the space complexity of Bellman-Ford?");
    expect(a1.retrieval?.layer).toBe("anchor");
    expect(a1.sources).toHaveLength(1);
    expect(a1.question).toBe("And its space complexity?");
    expect(a2.refused).toBe(true);
    expect(a2.partial).toBe(true);
    expect(a2.question).toBe("weather?");
  });
});
