"use client";

import { Moon, MessageSquarePlus, Search, LogIn, LogOut, Sun, MessageSquare } from "lucide-react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/AuthProvider";
import { useTheme } from "@/components/ThemeProvider";
import {
  CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList, CommandShortcut,
} from "@/components/ui/command";
import { useChatStore } from "./ChatStore";

export default function CommandPalette() {
  const router = useRouter();
  const { paletteOpen, setPaletteOpen, newChat, focusSearch, conversations } = useChatStore();
  const { user, logout } = useAuth();
  const { resolved, toggle } = useTheme();

  const run = (action: () => void) => () => {
    setPaletteOpen(false);
    action();
  };

  return (
    <CommandDialog open={paletteOpen} onOpenChange={setPaletteOpen} title="Command palette" description="Search for a command or a conversation">
      <CommandInput placeholder="Type a command or search conversations…" />
      <CommandList>
        <CommandEmpty>No results.</CommandEmpty>
        <CommandGroup heading="Actions">
          <CommandItem onSelect={run(newChat)}>
            <MessageSquarePlus aria-hidden /> New chat <CommandShortcut>⌘⇧O</CommandShortcut>
          </CommandItem>
          <CommandItem onSelect={run(focusSearch)}>
            <Search aria-hidden /> Search conversations
          </CommandItem>
          <CommandItem onSelect={run(toggle)}>
            {resolved === "dark" ? <Sun aria-hidden /> : <Moon aria-hidden />} Toggle theme
          </CommandItem>
          {user ? (
            <CommandItem onSelect={run(() => void logout())}>
              <LogOut aria-hidden /> Sign out
            </CommandItem>
          ) : (
            <CommandItem onSelect={run(() => router.push("/login"))}>
              <LogIn aria-hidden /> Sign in
            </CommandItem>
          )}
        </CommandGroup>
        {conversations.length > 0 && (
          <CommandGroup heading="Conversations">
            {conversations.slice(0, 8).map((c) => (
              <CommandItem key={c.id} value={`conversation ${c.title} ${c.id}`} onSelect={run(() => router.push(`/chat/${c.id}`))}>
                <MessageSquare aria-hidden /> <span className="truncate">{c.title}</span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
      </CommandList>
    </CommandDialog>
  );
}
