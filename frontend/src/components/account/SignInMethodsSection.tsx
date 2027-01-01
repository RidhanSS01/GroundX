"use client";

import { Check } from "lucide-react";
import { useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Pill } from "@/components/ui/pill";
import { API_BASE, apiJson, jsonBody } from "@/lib/api";
import { errorText } from "@/lib/authErrors";
import type { User } from "@/lib/types";
import Section, { Notice } from "./Section";

export const LINK_ERRORS: Record<string, string> = {
  github_already_linked: "That GitHub account is already linked to a different GroundX account (or this account already has one).",
  session_changed: "You were signed in as someone else when GitHub came back, so nothing was linked. Try again.",
  github_denied: "GitHub sign-in was cancelled, so nothing was linked.",
  github_failed: "GitHub could not be reached. Try again in a moment.",
};

export default function SignInMethodsSection({ user, linkResult }: { user: User; linkResult: { linked: boolean; error: string | null } }) {
  const { refreshUser } = useAuth();
  const github = user.identities.find((i) => i.provider === "github");
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [unlinkMsg, setUnlinkMsg] = useState<string | null>(null);

  async function savePassword(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const body = user.has_password ? { current_password: current, new_password: next } : { new_password: next };
      const res = await apiJson<{ user: User }>("/api/me/password", { method: "POST", ...jsonBody(body) });
      if (res.ok) {
        await refreshUser();
        setCurrent("");
        setNext("");
        setMsg({ tone: "ok", text: user.has_password ? "Password changed. Your other devices were signed out." : "Password set. You can now sign in with your email." });
      } else {
        setMsg({ tone: "error", text: errorText(res.status, res.data, "Could not change the password.") });
      }
    } catch {
      setMsg({ tone: "error", text: "Could not save. Check your connection and try again." });
    } finally {
      setBusy(false);
    }
  }

  async function unlink() {
    setUnlinkMsg(null);
    const res = await apiJson<User>("/api/me/identities/github/unlink", { method: "POST" });
    if (res.ok) await refreshUser();
    else setUnlinkMsg(errorText(res.status, res.data, "Could not unlink GitHub."));
  }

  return (
    <Section id="sign-in" title="Sign-in methods" description="Ways you can get into this account.">
      {linkResult.linked && <Notice tone="ok">GitHub is now linked to your account.</Notice>}
      {linkResult.error && <Notice tone="error">{LINK_ERRORS[linkResult.error] ?? "Linking GitHub did not work."}</Notice>}

      <div className="flex flex-col gap-3 rounded-xl border border-border p-4">
        <div className="flex flex-wrap items-center gap-3">
          <h3 className="font-medium">Password</h3>
          {user.has_password ? <Pill tone="ok">set</Pill> : <Pill tone="warn">not set</Pill>}
        </div>
        <form onSubmit={savePassword} className="flex max-w-[420px] flex-col gap-3">
          {user.has_password && (
            <div className="flex flex-col gap-1.5">
              <label htmlFor="current-password" className="text-sm">Current password</label>
              <Input id="current-password" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} className="h-10" />
            </div>
          )}
          <div className="flex flex-col gap-1.5">
            <label htmlFor="new-password" className="text-sm">{user.has_password ? "New password" : "Choose a password"}</label>
            <Input id="new-password" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} className="h-10" aria-describedby="pw-hint" />
            <p id="pw-hint" className="text-xs text-text-muted">At least 10 characters. Length matters more than symbols.</p>
          </div>
          <Button
            type="submit" disabled={busy || next.length < 10 || (user.has_password && !current)}
            className="h-10 self-start bg-brand px-4 font-semibold text-on-brand hover:bg-brand/90"
          >
            {busy ? "Saving…" : user.has_password ? "Change password" : "Set password"}
          </Button>
          {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
        </form>
      </div>

      <div className="flex flex-col gap-3 rounded-xl border border-border p-4">
        <div className="flex flex-wrap items-center gap-3">
          <h3 className="font-medium">GitHub</h3>
          {github ? <Pill tone="ok"><Check className="mr-1 size-3" aria-hidden />linked{github.login ? ` as ${github.login}` : ""}</Pill> : <Pill>not linked</Pill>}
        </div>
        {github ? (
          <>
            <div className="flex flex-wrap items-center gap-3">
              <Button variant="outline" onClick={unlink} disabled={!user.has_password} className="h-10 border-border-strong px-4">Unlink GitHub</Button>
              {!user.has_password && <span className="text-sm text-text-muted">Set a password first, so unlinking cannot lock you out.</span>}
            </div>
            {unlinkMsg && <Notice tone="error">{unlinkMsg}</Notice>}
          </>
        ) : (
          <a
            href={`${API_BASE}/api/auth/github/start?link=1`}
            className="flex h-10 items-center self-start rounded-lg border border-border-strong px-4 text-sm font-medium hover:bg-card-2"
          >
            Link GitHub
          </a>
        )}
      </div>
    </Section>
  );
}
