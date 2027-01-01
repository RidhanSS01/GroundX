"use client";

import { useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Pill } from "@/components/ui/pill";
import { apiFetch, apiJson, jsonBody } from "@/lib/api";
import { errorText } from "@/lib/authErrors";
import type { User } from "@/lib/types";
import Section, { Notice } from "./Section";

export default function ProfileSection({ user }: { user: User }) {
  const { refreshUser } = useAuth();
  const [name, setName] = useState(user.display_name);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [verifyMsg, setVerifyMsg] = useState<string | null>(null);
  const dirty = name.trim() !== user.display_name;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!dirty || busy) return;
    setBusy(true);
    setMsg(null);
    try {
      const res = await apiJson<User>("/api/me", { method: "PATCH", ...jsonBody({ display_name: name }) });
      if (res.ok) {
        await refreshUser();
        setName(res.data.display_name);
        setMsg({ tone: "ok", text: "Saved." });
      } else {
        setMsg({ tone: "error", text: errorText(res.status, res.data, "Could not save your name.") });
      }
    } catch {
      setMsg({ tone: "error", text: "Could not save. Check your connection and try again." });
    } finally {
      setBusy(false);
    }
  }

  async function resend() {
    setVerifyMsg(null);
    try {
      const resp = await apiFetch("/api/auth/verify-email/request", { method: "POST" });
      setVerifyMsg(resp.ok ? "Verification email sent. Check your inbox." : "Could not send the email. Try again shortly.");
    } catch {
      setVerifyMsg("Could not send the email. Check your connection.");
    }
  }

  return (
    <Section id="profile" title="Profile">
      <div className="flex items-center gap-4">
        {user.avatar_url ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={user.avatar_url} alt="" className="size-14 rounded-full" />
        ) : (
          <div className="flex size-14 items-center justify-center rounded-full bg-avatar text-xl font-semibold" aria-hidden>
            {user.display_name.slice(0, 1).toUpperCase()}
          </div>
        )}
        <div className="min-w-0">
          <p className="truncate font-medium">{user.display_name}</p>
          <p className="truncate text-sm text-text-muted">{user.email}</p>
        </div>
      </div>

      <form onSubmit={save} className="flex max-w-[420px] flex-col gap-2">
        <label htmlFor="display-name" className="text-sm font-medium">Display name</label>
        <div className="flex gap-2">
          <Input id="display-name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} className="h-10" autoComplete="name" />
          <Button type="submit" disabled={!dirty || busy || !name.trim()} className="h-10 bg-brand px-4 font-semibold text-on-brand hover:bg-brand/90">
            {busy ? "Saving…" : "Save"}
          </Button>
        </div>
        {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
      </form>

      <div className="flex flex-col gap-2 text-sm">
        <div className="flex flex-wrap items-center gap-3">
          <span className="font-medium">Email</span>
          <span className="text-text-2">{user.email}</span>
          {user.email_verified ? <Pill tone="ok">verified</Pill> : <Pill tone="warn">not verified</Pill>}
          {!user.email_verified && (
            <Button variant="outline" size="sm" onClick={resend} className="h-8 border-border-strong px-3">Resend verification email</Button>
          )}
        </div>
        {verifyMsg && <p role="status" className="text-text-muted">{verifyMsg}</p>}
      </div>
    </Section>
  );
}
