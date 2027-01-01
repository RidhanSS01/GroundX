"use client";

import { Library, MessageSquare, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { useChatStore } from "./ChatStore";
import ConversationList from "./ConversationList";
import Logo from "./Logo";
import UsageCard from "./UsageCard";
import UserMenu from "./UserMenu";

export const NEW_CHAT_HINT = "⌘⇧O";

export default function SidebarContent({ onNavigate }: { onNavigate: () => void }) {
  const { newChat, setPaletteOpen, searchInput } = useChatStore();
  const [query, setQuery] = useState("");
  const searchId = useId();

  return (
    <div className="flex h-full min-h-0 flex-col gap-4 p-4">
      <div className="flex items-center gap-2.5 px-1 pt-1 pb-2">
        <Logo />
        <span className="text-base font-semibold tracking-tight">GroundX</span>
        <span className="ml-auto rounded-md border border-border-strong px-1.5 font-mono text-[11px] text-text-muted">beta</span>
      </div>

      <Button
        variant="outline" onClick={newChat}
        className="h-10 w-full justify-start gap-2 rounded-lg border-border-strong bg-card-2 px-3 font-medium text-text"
      >
        <Plus aria-hidden /> New chat
        <span className="ml-auto font-mono text-[11px] font-normal text-text-muted" aria-hidden>{NEW_CHAT_HINT}</span>
      </Button>

      <div className="relative">
        <label htmlFor={searchId} className="sr-only">Search conversations</label>
        <input
          id={searchId} ref={searchInput} type="search" placeholder="Search" value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="h-10 w-full rounded-lg border border-border bg-bg pr-12 pl-9 text-sm text-text outline-none placeholder:text-text-subtle focus-visible:border-brand"
        />
        <Search className="pointer-events-none absolute top-3 left-3 size-4 text-text-muted" aria-hidden />
        <button
          type="button" onClick={() => setPaletteOpen(true)} aria-label="⌘K, open command palette"
          className="absolute top-2.5 right-2.5 rounded-[5px] border border-border-strong px-1.5 font-mono text-[11px] text-text-muted hover:text-text"
        >
          ⌘K
        </button>
      </div>

      <nav aria-label="Main" className="flex flex-col gap-0.5">
        <Link href="/chat" onClick={onNavigate} aria-current="page" className="flex h-9 items-center gap-2.5 rounded-md bg-card-2 px-2.5 font-medium">
          <MessageSquare className="size-4" aria-hidden /> Chat
        </Link>
        <Link href="/library" onClick={onNavigate} className="flex h-9 items-center gap-2.5 rounded-md px-2.5 text-text-2 hover:bg-card-2 hover:text-text">
          <Library className="size-4" aria-hidden /> Library
        </Link>
      </nav>

      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
        <ConversationList query={query} onNavigate={onNavigate} />
      </div>

      <UsageCard />
      <UserMenu />
    </div>
  );
}
