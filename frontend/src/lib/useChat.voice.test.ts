// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { useChat } from "./useChat";
import type { VoiceEvent } from "./voice/protocol";

vi.mock("./api", () => ({ apiFetch: vi.fn(), apiJson: vi.fn(), jsonBody: vi.fn() }));

function setup() {
  const onConversationChange = vi.fn();
  const { result } = renderHook(() => useChat({ isGuest: true, onConversationChange, onSettled: vi.fn() }));
  const send = (...events: object[]) => act(() => events.forEach((e) => result.current.onVoiceEvent(e as VoiceEvent)));
  return { result, send, onConversationChange };
}

const QUESTION = [
  { type: "transcript", text: " What is a heap? " },
  { type: "meta", conversation_id: "c1", query_id: "q1", rewritten_query: null },
  { type: "sources", sources: [{ source_file: "a.md", domain: "dsa" }], retrieval: { layer: "full_search" }, gateway: null },
  { type: "answer_delta", text: "A heap " },
  { type: "answer_delta", text: "is a tree [1]." },
];

it("a spoken question becomes the same messages as a typed one", () => {
  const { result, send, onConversationChange } = setup();
  send(...QUESTION);
  expect(result.current.conversationId).toBe("c1");
  expect(onConversationChange).toHaveBeenCalledTimes(1);           // the new chat appears in the sidebar
  expect(result.current.messages[1]).toMatchObject({ status: "streaming", content: "A heap is a tree [1]." });
  send({ type: "metrics", ttfa_ms: 1500 }, { type: "done", query_id: "q1", partial: false, gateway: { query_type: "x", final_model: "m" } });
  const [question, answer] = result.current.messages;
  expect(question).toMatchObject({ role: "user", content: "What is a heap?" });
  expect(answer).toMatchObject({ status: "done", partial: false, queryId: "q1", question: "What is a heap?", voice: { ttfa_ms: 1500 }, gateway: { final_model: "m" } });
  expect(answer.sources).toHaveLength(1);
});

it("silence adds nothing", () => {
  const { result, send } = setup();
  send({ type: "transcript", text: "  " }, { type: "vad", speaking: true });
  expect(result.current.messages).toEqual([]);
});

it("an interrupted answer keeps its text, and the next question gets its own", () => {
  const { result, send } = setup();
  send(...QUESTION, { type: "interrupted", reason: "speech" }, { type: "transcript", text: "And a trie?" }, { type: "answer_delta", text: "A trie" });
  expect(result.current.messages.map((m) => [m.content, m.partial])).toEqual([
    ["What is a heap?", false], ["A heap is a tree [1].", true], ["And a trie?", false], ["A trie", false],
  ]);
});

it("ending voice mode mid-answer marks it interrupted; after the answer it changes nothing", () => {
  const { result, send } = setup();
  send(...QUESTION);
  act(() => result.current.endVoiceAnswer());
  expect(result.current.messages[1]).toMatchObject({ status: "done", partial: true });
  send({ type: "transcript", text: "Again" }, { type: "done", query_id: "q2", partial: false, gateway: null });
  act(() => result.current.endVoiceAnswer());
  expect(result.current.messages[3]).toMatchObject({ status: "done", partial: false });
});

it("shows a rate limit with its retry time, and other failures as an error", () => {
  const { result, send } = setup();
  send({ type: "transcript", text: "One" }, { type: "error", code: "rate_limited", message: "", scope: "burst", retry_after_s: 12 });
  expect(result.current.messages[1]).toMatchObject({ status: "error", error: { kind: "rate_limited", retryAfterS: 12 } });
  send({ type: "transcript", text: "Two" }, { type: "error", code: "tts_unavailable", message: "" });
  expect(result.current.messages[3].status).toBe("streaming");     // the answer is still being written
  send({ type: "error", code: "answer_unavailable", message: "All models failed: " });
  expect(result.current.messages[3]).toMatchObject({ status: "error", error: { kind: "http", message: "No answer could be written right now. Please try again." } });
});

it("a refused question is shown as a refusal", () => {
  const { result, send } = setup();
  send({ type: "transcript", text: "Who won?" }, { type: "sources", sources: [], retrieval: { layer: "full_search", refused: true }, gateway: null },
    { type: "done", query_id: "q", partial: false, gateway: null });
  expect(result.current.messages[1].refused).toBe(true);
});
