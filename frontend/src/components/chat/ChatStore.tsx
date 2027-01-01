"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import {
  deleteConversation, fetchConversations, patchConversation,
} from "@/lib/chatApi";
import type { ConversationSummary } from "@/lib/types";

interface ChatStoreState {
  conversations: ConversationSummary[];
  hasMore: boolean;
  listLoading: boolean;
  listError: boolean;
  activeId: string | null;
  loadMore: () => Promise<void>;
  refresh: () => Promise<void>;
  rename: (id: string, title: string) => Promise<void>;
  remove: (id: string) => Promise<void>;
  newChat: () => void;
  newChatNonce: number;
  sidebarOpen: boolean;
  setSidebarOpen: (open: boolean) => void;
  paletteOpen: boolean;
  setPaletteOpen: (open: boolean) => void;
  searchInput: React.RefObject<HTMLInputElement | null>;
  focusSearch: () => void;
}

const ChatStoreContext = createContext<ChatStoreState | null>(null);

export function useChatStore(): ChatStoreState {
  const ctx = useContext(ChatStoreContext);
  if (!ctx) throw new Error("useChatStore must be used inside <ChatStoreProvider>");
  return ctx;
}

export function conversationIdFromPath(pathname: string): string | null {
  const match = pathname.match(/^\/chat\/([^/?#]+)/);
  return match ? decodeURIComponent(match[1]) : null;
}

function mergeById(fresh: ConversationSummary[], existing: ConversationSummary[]): ConversationSummary[] {
  const byId = new Map(existing.map((c) => [c.id, c]));
  for (const c of fresh) byId.set(c.id, c);
  return [...byId.values()].sort((a, b) => (a.updated_at < b.updated_at ? 1 : a.updated_at > b.updated_at ? -1 : a.id < b.id ? 1 : -1));
}

export default function ChatStoreProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { user, loading: authLoading } = useAuth();
  const activeId = conversationIdFromPath(pathname);

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState(false);
  const [newChatNonce, setNewChatNonce] = useState(0);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const searchInput = useRef<HTMLInputElement | null>(null);
  const loadingMore = useRef(false);

  const refresh = useCallback(async () => {
    try {
      const page = await fetchConversations(null);
      setConversations((prev) => mergeById(page.conversations, prev));
      setCursor((prev) => prev ?? page.next_cursor);
      setHasMore((prev) => prev || page.next_cursor !== null);
      setListError(false);
    } catch {
      setListError(true);
    } finally {
      setListLoading(false);
    }
  }, []);

  const loadMore = useCallback(async () => {
    if (loadingMore.current || !cursor) return;
    loadingMore.current = true;
    try {
      const page = await fetchConversations(cursor);
      setConversations((prev) => mergeById(page.conversations, prev));
      setCursor(page.next_cursor);
      setHasMore(page.next_cursor !== null);
    } catch {
      setListError(true);
    } finally {
      loadingMore.current = false;
    }
  }, [cursor]);

  // Load (and reload on sign-in or sign-out) once the session is known.
  const userId = user?.id ?? null;
  useEffect(() => {
    if (authLoading) return;
    let cancelled = false;
    (async () => {
      try {
        const page = await fetchConversations(null);
        if (cancelled) return;
        setConversations(page.conversations);
        setCursor(page.next_cursor);
        setHasMore(page.next_cursor !== null);
        setListError(false);
      } catch {
        if (!cancelled) setListError(true);
      } finally {
        if (!cancelled) setListLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [authLoading, userId]);

  const rename = useCallback(async (id: string, title: string) => {
    const updated = await patchConversation(id, { title });
    setConversations((prev) => prev.map((c) => (c.id === id ? { ...c, title: updated.title } : c)));
  }, []);

  const remove = useCallback(
    async (id: string) => {
      await deleteConversation(id);
      setConversations((prev) => prev.filter((c) => c.id !== id));
      if (conversationIdFromPath(window.location.pathname) === id) router.push("/chat");
    },
    [router],
  );

  const newChat = useCallback(() => {
    setNewChatNonce((n) => n + 1);
    setSidebarOpen(false);
    router.push("/chat");
  }, [router]);

  const focusSearch = useCallback(() => {
    if (window.matchMedia("(max-width: 1023px)").matches) setSidebarOpen(true);
    setTimeout(() => searchInput.current?.focus(), 50);
  }, []);

  const value = useMemo(
    () => ({
      conversations, hasMore, listLoading, listError, activeId, loadMore, refresh, rename, remove, newChat,
      newChatNonce, sidebarOpen, setSidebarOpen, paletteOpen, setPaletteOpen, searchInput, focusSearch,
    }),
    [conversations, hasMore, listLoading, listError, activeId, loadMore, refresh, rename, remove, newChat,
      newChatNonce, sidebarOpen, paletteOpen, focusSearch],
  );
  return <ChatStoreContext.Provider value={value}>{children}</ChatStoreContext.Provider>;
}
