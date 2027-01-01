"use client";

import { MoreHorizontal, Pencil, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { groupConversations } from "@/lib/groupConversations";
import type { ConversationSummary } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useChatStore } from "./ChatStore";

export function filterConversations(list: ConversationSummary[], query: string): ConversationSummary[] {
  const q = query.trim().toLowerCase();
  return q ? list.filter((c) => c.title.toLowerCase().includes(q)) : list;
}

function Row({ conversation, active, onNavigate }: { conversation: ConversationSummary; active: boolean; onNavigate: () => void }) {
  const store = useChatStore();
  const [renaming, setRenaming] = useState(false);
  const [title, setTitle] = useState(conversation.title);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState(false);

  const saveRename = async () => {
    const next = title.trim();
    setRenaming(false);
    if (!next || next === conversation.title) {
      setTitle(conversation.title);
      return;
    }
    try {
      await store.rename(conversation.id, next);
    } catch {
      setTitle(conversation.title);
      toast.error("Could not rename the conversation.");
    }
  };

  const doDelete = async () => {
    setBusy(true);
    try {
      await store.remove(conversation.id);
      setConfirmDelete(false);
      toast.success("Conversation deleted.");
    } catch {
      toast.error("Could not delete the conversation.");
    } finally {
      setBusy(false);
    }
  };

  if (renaming) {
    return (
      <input
        autoFocus
        aria-label="Conversation title"
        value={title}
        maxLength={120}
        onChange={(e) => setTitle(e.target.value)}
        onBlur={saveRename}
        onKeyDown={(e) => {
          if (e.key === "Enter") void saveRename();
          if (e.key === "Escape") {
            setTitle(conversation.title);
            setRenaming(false);
          }
        }}
        className="mx-1 rounded-md border border-border-strong bg-bg px-2 py-1.5 text-[13px] text-text outline-none"
      />
    );
  }

  return (
    <>
      <div className={cn("group/row relative flex items-center rounded-md", active ? "bg-card-2 text-text" : "text-text-2 hover:bg-card-2/60")}>
        <Link
          href={`/chat/${conversation.id}`}
          onClick={onNavigate}
          aria-current={active ? "page" : undefined}
          className="block min-w-0 flex-1 truncate rounded-md px-2.5 py-[7px] text-[13px]"
          title={conversation.title}
        >
          {conversation.title}
        </Link>
        <DropdownMenu>
          <DropdownMenuTrigger
            render={
              <button
                type="button"
                aria-label={`Actions for ${conversation.title}`}
                className="mr-1 flex size-7 shrink-0 items-center justify-center rounded-md text-text-muted opacity-0 group-focus-within/row:opacity-100 group-hover/row:opacity-100 hover:text-text focus-visible:opacity-100 aria-expanded:opacity-100 max-lg:opacity-100"
              />
            }
          >
            <MoreHorizontal className="size-4" aria-hidden />
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-40">
            <DropdownMenuItem onClick={() => setRenaming(true)}>
              <Pencil aria-hidden /> Rename
            </DropdownMenuItem>
            <DropdownMenuItem variant="destructive" onClick={() => setConfirmDelete(true)}>
              <Trash2 aria-hidden /> Delete
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      <Dialog open={confirmDelete} onOpenChange={setConfirmDelete}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete this conversation?</DialogTitle>
            <DialogDescription>
              &ldquo;{conversation.title}&rdquo; and its messages will be removed. This cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmDelete(false)} disabled={busy}>Cancel</Button>
            <Button onClick={doDelete} disabled={busy} className="bg-danger-bg text-danger-fg hover:bg-danger-bg/80">
              {busy ? "Deleting…" : "Delete"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

export default function ConversationList({ query, onNavigate }: { query: string; onNavigate: () => void }) {
  const { conversations, hasMore, listLoading, listError, activeId, loadMore } = useChatStore();
  const sentinel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = sentinel.current;
    if (!el || !hasMore || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) void loadMore();
    }, { rootMargin: "120px" });
    observer.observe(el);
    return () => observer.disconnect();
  }, [hasMore, loadMore, conversations.length]);

  if (listLoading) {
    return (
      <div className="flex flex-col gap-2 px-1" role="status" aria-label="Loading conversations">
        {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-7 bg-card-2" />)}
      </div>
    );
  }
  if (listError && conversations.length === 0) {
    return <p className="px-2.5 text-xs text-text-muted">Could not load conversations.</p>;
  }

  const filtered = filterConversations(conversations, query);
  if (conversations.length === 0) {
    return <p className="px-2.5 text-xs text-text-muted">No conversations yet. Ask your first question.</p>;
  }
  if (filtered.length === 0) {
    return <p className="px-2.5 text-xs text-text-muted">No loaded conversations match &ldquo;{query}&rdquo;.</p>;
  }

  return (
    <nav aria-label="Conversations" className="flex flex-col gap-0.5">
      {groupConversations(filtered).map((group) => (
        <div key={group.label} className="flex flex-col gap-0.5">
          <div className="px-2.5 pt-3 pb-1.5 text-[11px] font-medium tracking-wider text-text-subtle uppercase">{group.label}</div>
          {group.items.map((c) => (
            <Row key={c.id} conversation={c} active={c.id === activeId} onNavigate={onNavigate} />
          ))}
        </div>
      ))}
      {hasMore && !query && <div ref={sentinel} className="h-6" aria-hidden />}
    </nav>
  );
}
