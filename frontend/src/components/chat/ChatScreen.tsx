"use client";

import { Menu, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { apiJson } from "@/lib/api";
import { safeDomainParam, safeQuestionParam } from "@/lib/kb";
import type { DomainInfo } from "@/lib/types";
import { useChat } from "@/lib/useChat";
import type { VoiceEvent } from "@/lib/voice/protocol";
import { useVoice } from "@/lib/voice/useVoice";
import { conversationIdFromPath, useChatStore } from "./ChatStore";
import Composer from "./Composer";
import Logo from "./Logo";
import MessageView, { UserBubble } from "./MessageView";
import SourcesPanel from "./SourcesPanel";
import VerifyBanner from "./VerifyBanner";
import VoiceBar from "./VoiceBar";

export const SUGGESTIONS = [
  { domain: "DSA", question: "How does Bellman-Ford handle negative edge weights?" },
  { domain: "Databases", question: "What does ACID mean in a database?" },
  { domain: "Caching", question: "How does LRU eviction work?" },
  { domain: "Messaging", question: "How does Kafka partition messages?" },
];

export default function ChatScreen() {
  const pathname = usePathname();
  const routeId = conversationIdFromPath(pathname);
  const { user, usage, refreshUsage } = useAuth();
  const store = useChatStore();
  const isGuest = !user;

  const [announcement, setAnnouncement] = useState("");
  // "Ask about this" in the library opens /chat?domain=…&q=…: the domain is selected and the question
  // typed (not sent), so the person decides when to ask. Both are validated and then removed from the URL.
  const searchParams = useSearchParams();
  const [prefill] = useState(() => ({
    domain: routeId ? null : safeDomainParam(searchParams.get("domain")),
    question: routeId ? "" : safeQuestionParam(searchParams.get("q")),
  }));
  const [value, setValue] = useState(prefill.question);
  const [domains, setDomains] = useState<DomainInfo[]>([]);
  const [selectedDomains, setSelectedDomains] = useState<string[]>(prefill.domain ? [prefill.domain] : []);
  const [selection, setSelection] = useState<{ messageId: string; n: number | null; nonce: number } | null>(null);
  const [sourcesOpen, setSourcesOpen] = useState(false);

  const chat = useChat({
    isGuest,
    onConversationChange: store.refresh,
    onSettled: (outcome) => {
      void refreshUsage();
      setAnnouncement((prev) => (outcome === "done" ? (prev === "Answer complete." ? "Answer complete. " : "Answer complete.") : "The answer failed."));
    },
  });
  const { getConversationId, load, reset, conversationId, onVoiceEvent, endVoiceAnswer } = chat;

  const stickToBottom = useRef(true);
  const voice = useVoice({
    isGuest,
    onEvent: useCallback(
      (event: VoiceEvent) => {
        if (event.type === "transcript") {
          stickToBottom.current = true;
          setSelection(null);
        }
        onVoiceEvent(event);
        if (event.type === "done" || event.type === "interrupted") void refreshUsage();
      },
      [onVoiceEvent, refreshUsage],
    ),
    onEnd: endVoiceAnswer,
  });
  const { stop: stopVoice } = voice;

  useEffect(() => {
    if ((prefill.domain || prefill.question) && window.location.search) {
      window.history.replaceState(window.history.state, "", window.location.pathname);
    }
  }, [prefill]);

  // The URL drives which conversation is open, except when the chat itself just created one (then
  // the URL is updated to match and nothing needs loading).
  useEffect(() => {
    if (routeId === getConversationId()) return;
    stopVoice();
    if (routeId) void load(routeId);
    else reset();
  }, [routeId, getConversationId, load, reset, stopVoice]);

  // "New chat" while already on /chat (a chat that never got saved, e.g. its first send failed)
  // changes no URL, so the store's counter tells us to clear the screen.
  const { newChatNonce } = store;
  useEffect(() => {
    if (newChatNonce === 0) return;
    stopVoice();
    reset();
  }, [newChatNonce, reset, stopVoice]);

  useEffect(() => {
    if (conversationId && conversationIdFromPath(window.location.pathname) !== conversationId) {
      window.history.replaceState(window.history.state, "", `/chat/${conversationId}`);
    }
  }, [conversationId]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const res = await apiJson<{ domains: DomainInfo[] }>("/api/kb/domains");
      if (!cancelled && res.ok) setDomains(res.data.domains);
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Keep the newest text in view while it streams, unless the reader scrolled up.
  const scroller = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = scroller.current;
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight;
  }, [chat.messages]);

  const { messages } = chat;
  const lastWithSources = useMemo(
    () => [...messages].reverse().find((m) => m.role === "assistant" && m.sources.length > 0),
    [messages],
  );
  const panelMessage = messages.find((m) => m.id === selection?.messageId) ?? lastWithSources;

  const ask = useCallback(
    (question: string) => {
      stickToBottom.current = true;
      setSelection(null);
      stopVoice();                                   // one answer at a time
      void chat.send(question, selectedDomains);
    },
    [chat, selectedDomains, stopVoice],
  );

  const summary = store.conversations.find((c) => c.id === conversationId);
  const title = summary?.title ?? (messages.find((m) => m.role === "user")?.content.slice(0, 60) || "New chat");
  const headerDomains = summary?.domains ?? (selectedDomains.length ? selectedDomains : null);

  const selectSource = (messageId: string, n: number) => {
    setSelection((prev) => ({ messageId, n, nonce: (prev?.nonce ?? 0) + 1 }));
    if (window.matchMedia("(max-width: 1279px)").matches) setSourcesOpen(true);
  };
  const openSources = (messageId: string) => {
    setSelection((prev) => ({ messageId, n: null, nonce: (prev?.nonce ?? 0) + 1 }));
    setSourcesOpen(true);
  };

  const panel = (
    <SourcesPanel
      sources={panelMessage?.sources ?? []}
      retrieval={panelMessage?.retrieval ?? null}
      selected={selection && selection.messageId === panelMessage?.id ? selection.n : null}
      selectionNonce={selection?.nonce ?? 0}
    />
  );

  const empty = messages.length === 0 && !chat.loading && !chat.loadError;

  return (
    <div className="flex min-h-0 flex-1">
      <section className="flex min-w-0 flex-1 flex-col" aria-label="Conversation">
        <VerifyBanner />
        <header className="flex min-h-14 flex-wrap items-center gap-3 border-b border-divider px-4 sm:px-6">
          <Button
            variant="ghost" size="icon" className="size-9 border border-border text-text-muted lg:hidden"
            aria-label="Open navigation" onClick={() => store.setSidebarOpen(true)}
          >
            <Menu aria-hidden />
          </Button>
          <h1 className="min-w-0 truncate text-[15px] font-semibold">{title}</h1>
          {headerDomains?.map((d) => (
            <span key={d} className="rounded-md border border-border-strong bg-card-2 px-[7px] py-px font-mono text-[11px] text-text-2 uppercase">{d}</span>
          ))}
        </header>

        <div
          ref={scroller}
          onScroll={(e) => {
            const el = e.currentTarget;
            stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
          }}
          className="flex-1 overflow-y-auto"
        >
          <div className="mx-auto flex w-full max-w-[760px] flex-col gap-7 px-4 py-7 sm:px-6">
            {chat.loading && (
              <div className="space-y-4" role="status" aria-label="Loading conversation">
                <Skeleton className="ml-auto h-10 w-2/3 bg-card-2" />
                <Skeleton className="h-24 w-full bg-card-2" />
              </div>
            )}
            {chat.loadError && (
              <div role="alert" className="rounded-lg border border-danger-border bg-danger-bg p-3 text-sm text-danger-fg">
                {chat.loadError}{" "}
                <Link href="/chat" className="underline underline-offset-3">Start a new chat</Link>
              </div>
            )}
            {empty && (
              <div className="flex flex-col items-center gap-6 pt-8 text-center sm:pt-16">
                <Logo size={36} />
                <div>
                  <h2 className="text-2xl font-semibold tracking-tight">What do you want to study?</h2>
                  <p className="mt-2 text-text-muted">Answers come only from the knowledge base, with sources you can check.</p>
                </div>
                <ul className="grid w-full max-w-[640px] gap-2.5 text-left sm:grid-cols-2">
                  {SUGGESTIONS.map((s) => (
                    <li key={s.domain}>
                      <button
                        type="button" onClick={() => ask(s.question)}
                        className="flex h-full w-full flex-col gap-1 rounded-lg border border-border bg-card p-3 text-left hover:border-border-strong hover:bg-card-2"
                      >
                        <span className="font-mono text-[11px] text-brand">{s.domain}</span>
                        <span className="text-sm">{s.question}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {messages.map((m) =>
              m.role === "user" ? (
                <UserBubble key={m.id} message={m} />
              ) : (
                <MessageView
                  key={m.id} message={m} isGuest={isGuest}
                  onSelectSource={selectSource} onOpenSources={openSources}
                  onRetry={(id) => {
                    stopVoice();
                    chat.retry(id, selectedDomains);
                  }}
                />
              ),
            )}
          </div>
        </div>

        <div className="flex flex-col items-center gap-2 px-4 pt-4 pb-5 sm:px-6">
          {voice.notice && (
            <div role="alert" className="flex w-full max-w-[760px] items-center gap-3 rounded-lg border border-warning-border bg-card py-1.5 pr-1.5 pl-3 text-sm">
              <span className="flex-1">{voice.notice}</span>
              <Button variant="ghost" size="icon" aria-label="Dismiss" onClick={voice.dismissNotice} className="size-9 text-text-muted"><X aria-hidden /></Button>
            </div>
          )}
          {voice.phase ? (
            <VoiceBar
              phase={voice.phase} muted={voice.muted} caption={voice.caption} meterRef={voice.meterRef}
              onInterrupt={voice.interrupt} onFinishSpeaking={voice.finishSpeaking} onToggleMuted={voice.toggleMuted} onEnd={voice.stop}
            />
          ) : (
            <Composer
              value={value} onChange={setValue} streaming={chat.streaming} onStop={chat.stop}
              onSubmit={() => {
                const text = value;
                setValue("");
                ask(text);
              }}
              domains={domains} selectedDomains={selectedDomains} onDomainsChange={setSelectedDomains}
              autoFocusKey={`${store.newChatNonce}-${conversationId ?? "new"}`}
              onStartVoice={() => voice.start(getConversationId(), selectedDomains)}
            />
          )}
          <p className="text-center text-xs text-text-subtle">
            Answers come only from the knowledge base. Unreviewed sources are marked.
            {voice.phase && " Your speech is sent to a speech recognition service."}
            {usage && !usage.unlimited && usage.bucket && usage.bucket.tokens < 5 && " A full answer costs 5 units."}
          </p>
        </div>
        <div role="status" aria-live="polite" className="sr-only">{voice.phase === null ? announcement : voice.phase === "connecting" ? "" : "Voice mode is on. Ask your question."}</div>
      </section>

      <aside aria-label="Sources" className="hidden w-[320px] shrink-0 overflow-y-auto border-l border-divider bg-panel p-5 xl:block">
        {panel}
      </aside>

      <Sheet open={sourcesOpen} onOpenChange={setSourcesOpen}>
        <SheetContent side="right" className="w-[340px] max-w-[90vw] gap-0 overflow-y-auto border-divider bg-panel p-5">
          <SheetTitle className="sr-only">Sources</SheetTitle>
          <SheetDescription className="sr-only">Sources used for the selected answer</SheetDescription>
          {panel}
        </SheetContent>
      </Sheet>
    </div>
  );
}
