import { useCallback, useRef, useState } from "react";
import {
  ChatStreamError, fetchConversation, storedToChat, streamAnswer,
} from "./chatApi";
import { describeRateLimit } from "./rateLimit";
import type { ChatMessage } from "./types";
import { describeVoiceError, endsAnswer, type VoiceEvent } from "./voice/protocol";

let counter = 0;
const localId = () => `local-${Date.now()}-${counter++}`;

interface Options {
  isGuest: boolean;
  /** A conversation was created or updated: refresh the sidebar. */
  onConversationChange: () => void;
  /** An answer finished (or failed): refresh the usage meter. */
  onSettled: (outcome: "done" | "error") => void;
}

export function useChat({ isGuest, onConversationChange, onSettled }: Options) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const conversationRef = useRef<string | null>(null);
  const messagesRef = useRef<ChatMessage[]>([]);

  const commit = useCallback((next: ChatMessage[] | ((prev: ChatMessage[]) => ChatMessage[])) => {
    setMessages((prev) => {
      const value = typeof next === "function" ? next(prev) : next;
      messagesRef.current = value;
      return value;
    });
  }, []);

  const patchAssistant = useCallback(
    (id: string, patch: Partial<ChatMessage> | ((m: ChatMessage) => Partial<ChatMessage>)) =>
      commit((prev) =>
        prev.map((m) => (m.id === id ? { ...m, ...(typeof patch === "function" ? patch(m) : patch) } : m)),
      ),
    [commit],
  );

  const setConversation = useCallback((id: string | null) => {
    conversationRef.current = id;
    setConversationId(id);
  }, []);

  const streaming = messages.some((m) => m.status === "streaming");

  /** Adds the question and an empty answer to fill in; returns the answer's id. */
  const addTurn = useCallback(
    (text: string) => {
      const assistantId = localId();
      commit((prev) => [
        ...prev,
        {
          id: localId(), role: "user", content: text, rewrittenQuery: null, queryId: null, sources: [],
          retrieval: null, gateway: null, partial: false, refused: false, status: "done",
        },
        {
          id: assistantId, role: "assistant", content: "", rewrittenQuery: null, queryId: null, sources: [],
          retrieval: null, gateway: null, partial: false, refused: false, status: "streaming", question: text,
        },
      ]);
      return assistantId;
    },
    [commit],
  );

  const send = useCallback(
    async (question: string, domains: string[]) => {
      const text = question.trim();
      if (!text) return;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      const assistantId = addTurn(text);

      try {
        await streamAnswer(
          { question: text, domains, conversationId: conversationRef.current, signal: controller.signal, isGuest },
          {
            onMeta: (meta) => {
              const isNew = conversationRef.current === null;
              if (meta.conversation_id) setConversation(meta.conversation_id);
              patchAssistant(assistantId, { queryId: meta.query_id, rewrittenQuery: meta.rewritten_query });
              if (isNew) onConversationChange();
            },
            onToken: (token) => patchAssistant(assistantId, (m) => ({ content: m.content + token })),
            onFinal: (final) =>
              patchAssistant(assistantId, {
                status: "done",
                queryId: final.query_id ?? null,
                sources: final.sources ?? [],
                retrieval: final.retrieval ?? null,
                gateway: final.gateway ?? null,
                partial: Boolean(final.partial),
                refused: Boolean(final.retrieval?.refused),
              }),
          },
        );
        patchAssistant(assistantId, (m) => (m.status === "streaming" ? { status: "done", partial: true } : {}));
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          // Stop button: what was written stays, flagged as interrupted (the server stores it as partial).
          patchAssistant(assistantId, { status: "done", partial: true });
        } else if (err instanceof ChatStreamError) {
          patchAssistant(assistantId, (m) =>
            err.info.kind === "network" && m.content
              ? { status: "done", partial: true }
              : { status: "error", error: err.info },
          );
        } else {
          patchAssistant(assistantId, { status: "error", error: { kind: "network", message: "Something went wrong." } });
        }
      } finally {
        if (abortRef.current === controller) abortRef.current = null;
        onConversationChange();
        const last = messagesRef.current.find((m) => m.id === assistantId);
        onSettled(last?.status === "error" ? "error" : "done");
      }
    },
    [addTurn, isGuest, onConversationChange, onSettled, patchAssistant, setConversation],
  );

  // Voice mode: the same two messages per question, filled from WebSocket events instead of SSE.
  const voiceAnswerRef = useRef<string | null>(null);

  const endVoiceAnswer = useCallback(() => {
    if (!voiceAnswerRef.current) return;
    patchAssistant(voiceAnswerRef.current, { status: "done", partial: true });
    voiceAnswerRef.current = null;
    onConversationChange();
  }, [onConversationChange, patchAssistant]);

  const onVoiceEvent = useCallback(
    (event: VoiceEvent) => {
      if (event.type === "transcript") {
        const text = event.text.trim();
        if (text) voiceAnswerRef.current = addTurn(text);
        return;
      }
      const id = voiceAnswerRef.current;
      if (!id) return;
      switch (event.type) {
        case "meta": {
          const isNew = conversationRef.current === null;
          if (event.conversation_id) setConversation(event.conversation_id);
          patchAssistant(id, { queryId: event.query_id, rewrittenQuery: event.rewritten_query });
          if (isNew) onConversationChange();
          break;
        }
        case "sources":
          patchAssistant(id, { sources: event.sources, retrieval: event.retrieval, gateway: event.gateway });
          break;
        case "answer_delta":
          patchAssistant(id, (m) => ({ content: m.content + event.text }));
          break;
        case "metrics":
          patchAssistant(id, { voice: event });
          break;
        case "interrupted":
          endVoiceAnswer();
          break;
        case "done":
          patchAssistant(id, (m) => ({
            status: "done", partial: event.partial, gateway: event.gateway ?? m.gateway, refused: Boolean(m.retrieval?.refused),
          }));
          voiceAnswerRef.current = null;
          onConversationChange();
          break;
        case "error":
          if (!endsAnswer(event.code)) break;
          patchAssistant(id, {
            status: "error",
            error: event.code === "rate_limited"
              ? { kind: "rate_limited", message: describeRateLimit(event, isGuest), retryAfterS: event.retry_after_s, scope: event.scope }
              : { kind: "http", message: describeVoiceError(event, isGuest) },
          });
          voiceAnswerRef.current = null;
          break;
      }
    },
    [addTurn, endVoiceAnswer, isGuest, onConversationChange, patchAssistant, setConversation],
  );

  const stop = useCallback(() => abortRef.current?.abort(), []);

  const retry = useCallback(
    (assistantId: string, domains: string[]) => {
      const list = messagesRef.current;
      const index = list.findIndex((m) => m.id === assistantId);
      const question = list[index]?.question;
      if (index < 1 || !question) return;
      // Drop the failed answer and the user message that asked it, then ask again.
      commit(list.filter((_, i) => i !== index && i !== index - 1));
      void send(question, domains);
    },
    [commit, send],
  );

  const reset = useCallback(() => {
    abortRef.current?.abort();
    setConversation(null);
    commit([]);
    setLoading(false);
    setLoadError(null);
  }, [commit, setConversation]);

  const load = useCallback(
    async (id: string) => {
      abortRef.current?.abort();
      setConversation(id);
      setLoading(true);
      setLoadError(null);
      commit([]);
      try {
        const data = await fetchConversation(id);
        if (conversationRef.current !== id) return;
        if (!data) {
          setLoadError("This conversation was not found. It may have been deleted.");
          setConversation(null);
        } else {
          commit(storedToChat(data.messages));
        }
      } catch {
        if (conversationRef.current === id) setLoadError("Could not load this conversation.");
      } finally {
        if (conversationRef.current === id || conversationRef.current === null) setLoading(false);
      }
    },
    [commit, setConversation],
  );

  const getConversationId = useCallback(() => conversationRef.current, []);

  return { messages, conversationId, getConversationId, streaming, loading, loadError, send, stop, retry, reset, load, onVoiceEvent, endVoiceAnswer };
}
