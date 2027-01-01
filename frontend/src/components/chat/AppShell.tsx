"use client";

import { useEffect } from "react";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import ChatStoreProvider, { useChatStore } from "./ChatStore";
import CommandPalette from "./CommandPalette";
import SidebarContent from "./Sidebar";

/** ⌘K / Ctrl+K opens the palette; ⌘⇧O / Ctrl+Shift+O starts a new chat (⌘N is reserved by browsers). */
export function matchShortcut(e: Pick<KeyboardEvent, "key" | "metaKey" | "ctrlKey" | "shiftKey" | "altKey">): "palette" | "new-chat" | null {
  if (!(e.metaKey || e.ctrlKey) || e.altKey) return null;
  const key = e.key.toLowerCase();
  if (key === "k" && !e.shiftKey) return "palette";
  if (key === "o" && e.shiftKey) return "new-chat";
  return null;
}

function Shell({ children }: { children: React.ReactNode }) {
  const { sidebarOpen, setSidebarOpen, paletteOpen, setPaletteOpen, newChat } = useChatStore();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const action = matchShortcut(e);
      if (!action) return;
      e.preventDefault();
      if (action === "palette") setPaletteOpen(!paletteOpen);
      else newChat();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [paletteOpen, setPaletteOpen, newChat]);

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-bg text-text">
      <aside aria-label="Sidebar" className="hidden w-[248px] shrink-0 border-r border-divider bg-panel lg:block">
        <SidebarContent onNavigate={() => undefined} />
      </aside>

      <Sheet open={sidebarOpen} onOpenChange={setSidebarOpen}>
        <SheetContent side="left" className="w-[288px] max-w-[85vw] gap-0 border-divider bg-panel p-0">
          <SheetTitle className="sr-only">Navigation</SheetTitle>
          <SheetDescription className="sr-only">Conversations, search and account</SheetDescription>
          <SidebarContent onNavigate={() => setSidebarOpen(false)} />
        </SheetContent>
      </Sheet>

      <div className="flex min-w-0 flex-1 flex-col">{children}</div>
      <CommandPalette />
    </div>
  );
}

export default function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <ChatStoreProvider>
      <Shell>{children}</Shell>
    </ChatStoreProvider>
  );
}
