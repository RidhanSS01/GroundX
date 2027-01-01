"use client";

import { Laptop, Smartphone } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { Button } from "@/components/ui/button";
import { Pill } from "@/components/ui/pill";
import { Skeleton } from "@/components/ui/skeleton";
import { apiFetch, apiJson } from "@/lib/api";
import { timeAgo } from "@/lib/time";
import type { DeviceSession } from "@/lib/types";
import Section, { Notice } from "./Section";

export default function SessionsSection() {
  const router = useRouter();
  const { logout } = useAuth();
  const [sessions, setSessions] = useState<DeviceSession[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const [reloadKey, setReloadKey] = useState(0);
  const reload = () => setReloadKey((k) => k + 1);

  useEffect(() => {
    let cancelled = false;
    apiJson<{ sessions: DeviceSession[] }>("/api/me/sessions")
      .then((res) => {
        if (cancelled) return;
        if (res.ok) {
          setSessions(res.data.sessions);
          setError(null);
        } else {
          setError("Your sessions could not be loaded.");
        }
      })
      .catch(() => !cancelled && setError("Your sessions could not be loaded. Check your connection."));
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  async function revoke(s: DeviceSession) {
    setBusyId(s.id);
    try {
      const resp = await apiFetch(`/api/me/sessions/${s.id}`, { method: "DELETE" });
      if (!resp.ok) {
        setError("That session could not be revoked.");
        return;
      }
      if (s.current) {
        await logout();
        router.replace("/login");
        return;
      }
      reload();
    } catch {
      setError("That session could not be revoked. Check your connection.");
    } finally {
      setBusyId(null);
    }
  }

  async function signOutEverywhere() {
    setBusyId("all");
    try {
      const resp = await apiFetch("/api/auth/logout-all", { method: "POST" });
      if (!resp.ok) {
        setError("Could not sign out everywhere.");
        return;
      }
      await logout();
      router.replace("/login");
    } catch {
      setError("Could not sign out everywhere. Check your connection.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <Section
      id="sessions" title="Sessions"
      description="Browsers and devices signed in to your account. Revoke one you do not recognise; it is signed out on its next request."
    >
      {error && <Notice tone="error">{error}</Notice>}
      {sessions === null && !error && <div className="space-y-2" role="status" aria-label="Loading sessions"><Skeleton className="h-14 bg-card-2" /><Skeleton className="h-14 bg-card-2" /></div>}
      {sessions && sessions.length === 0 && <p className="text-sm text-text-muted">No active sessions.</p>}
      {sessions && sessions.length > 0 && (
        <ul className="divide-y divide-divider overflow-hidden rounded-xl border border-border">
          {sessions.map((s) => {
            const Icon = /iOS|Android/.test(s.device) ? Smartphone : Laptop;
            return (
              <li key={s.id} className="flex flex-wrap items-center gap-3 p-3.5">
                <Icon className="size-5 shrink-0 text-text-muted" aria-hidden />
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-2 font-medium">
                    {s.device}
                    {s.current && <Pill tone="brand">this device</Pill>}
                  </p>
                  <p className="text-xs text-text-muted">
                    Signed in {timeAgo(s.created_at)} · last used {timeAgo(s.last_used_at)}
                    {s.ip && <> · network <span className="font-mono">{s.ip}</span></>}
                  </p>
                </div>
                <Button
                  variant="outline" size="sm" disabled={busyId !== null} onClick={() => revoke(s)}
                  aria-label={s.current ? `Sign out of this device (${s.device})` : `Revoke ${s.device}`}   // contains the visible text
                  className="h-9 border-border-strong px-3"
                >
                  {busyId === s.id ? "Revoking…" : s.current ? "Sign out" : "Revoke"}
                </Button>
              </li>
            );
          })}
        </ul>
      )}
      <div>
        <Button variant="outline" onClick={signOutEverywhere} disabled={busyId !== null} className="h-10 border-border-strong px-4">
          {busyId === "all" ? "Signing out…" : "Sign out everywhere"}
        </Button>
      </div>
    </Section>
  );
}
