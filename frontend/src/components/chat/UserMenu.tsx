"use client";

import { LogOut, Moon, Settings, ShieldCheck, Sun, UserRound } from "lucide-react";
import Link from "next/link";
import { useAuth } from "@/components/AuthProvider";
import { useTheme } from "@/components/ThemeProvider";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

export default function UserMenu() {
  const { user, loading, logout } = useAuth();
  const { resolved, toggle } = useTheme();

  if (loading) return <div className="h-9" aria-hidden />;
  if (!user) {
    return (
      <div className="flex flex-col gap-2">
        <Link href="/login" className="flex h-10 items-center justify-center rounded-lg bg-brand text-sm font-semibold text-on-brand hover:bg-brand/90">
          Sign in
        </Link>
        <div className="flex items-center justify-between text-xs text-text-muted">
          <Link href="/signup" className="underline underline-offset-3 hover:text-text">Create an account</Link>
          <Button variant="ghost" size="icon" aria-label={resolved === "dark" ? "Switch to light theme" : "Switch to dark theme"} onClick={toggle} className="size-8 text-text-muted">
            {resolved === "dark" ? <Sun aria-hidden /> : <Moon aria-hidden />}
          </Button>
        </div>
      </div>
    );
  }
  const initial = user.display_name.slice(0, 1).toUpperCase();
  return (
    <div className="flex items-center gap-2.5 p-1">
      {user.avatar_url ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={user.avatar_url} alt="" className="size-8 rounded-full" />
      ) : (
        <div className="flex size-8 items-center justify-center rounded-full bg-avatar text-[13px] font-semibold" aria-hidden>{initial}</div>
      )}
      <div className="flex min-w-0 flex-col">
        <span className="truncate font-medium">{user.display_name}</span>
        <span className="text-xs text-text-muted">{user.role === "admin" ? "Admin" : "Free plan"}</span>
      </div>
      <DropdownMenu>
        <DropdownMenuTrigger
          render={<Button variant="ghost" size="icon" aria-label="Account menu" className="ml-auto size-9 border border-transparent text-text-muted hover:text-text" />}
        >
          <Settings aria-hidden />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" side="top" className="w-60">
          <DropdownMenuLabel className="space-y-0.5">
            <div className="text-sm font-medium text-text">{user.display_name}</div>
            <div className="text-xs font-normal break-all text-text-muted">{user.email}</div>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem render={<Link href="/account" />}>
            <UserRound aria-hidden /> Account
          </DropdownMenuItem>
          {user.role === "admin" && (
            <DropdownMenuItem render={<Link href="/admin" />}>
              <ShieldCheck aria-hidden /> Admin dashboard
            </DropdownMenuItem>
          )}
          <DropdownMenuItem onClick={toggle}>
            {resolved === "dark" ? <Sun aria-hidden /> : <Moon aria-hidden />}
            {resolved === "dark" ? "Light theme" : "Dark theme"}
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => void logout()}>
            <LogOut aria-hidden /> Sign out
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}
