"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { useAuth } from "@/components/AuthProvider";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Pill } from "@/components/ui/pill";
import { apiJson, jsonBody } from "@/lib/api";
import type { AdminUser } from "@/lib/admin";
import { timeAgo } from "@/lib/time";
import { FIELD, Panel, PanelState } from "./Panel";

type Page = { users: AdminUser[]; next_cursor: string | null };
const PLANS = ["free", "admin"];

export default function UsersPanel() {
  const { user: me } = useAuth();
  const [input, setInput] = useState("");
  const [query, setQuery] = useState("");
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [more, setMore] = useState(false);
  const [confirm, setConfirm] = useState<AdminUser | null>(null);
  const [busy, setBusy] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const t = setTimeout(() => setQuery(input.trim()), 300);     // search as you type, without a request per key
    return () => clearTimeout(t);
  }, [input]);

  const pathFor = useCallback((c: string | null) => {
    const p = new URLSearchParams({ limit: "25" });
    if (query) p.set("query", query);
    if (c) p.set("cursor", c);
    return `/api/admin/users?${p}`;
  }, [query]);

  useEffect(() => {
    let cancelled = false;
    apiJson<Page>(pathFor(null))
      .then((res) => {
        if (cancelled) return;
        if (res.ok) { setUsers(res.data.users); setCursor(res.data.next_cursor); setError(null); }
        else setError(`The server answered ${res.status}.`);
        setLoading(false);
      })
      .catch(() => { if (!cancelled) { setError("Could not reach the server."); setLoading(false); } });
    return () => { cancelled = true; };
  }, [pathFor, reloadKey]);

  async function loadMore() {
    if (!cursor) return;
    setMore(true);
    const res = await apiJson<Page>(pathFor(cursor)).catch(() => null);
    if (res?.ok) { setUsers((prev) => [...prev, ...res.data.users]); setCursor(res.data.next_cursor); }
    else toast.error("Could not load more.");
    setMore(false);
  }

  async function patch(u: AdminUser, body: { status?: string; plan?: string }) {
    setBusy(true);
    try {
      const res = await apiJson<AdminUser & { detail?: string }>(`/api/admin/users/${u.id}`, { method: "PATCH", ...jsonBody(body) });
      if (res.ok) {
        setUsers((prev) => prev.map((x) => (x.id === u.id ? res.data : x)));
        toast.success(body.status === "disabled" ? `${u.email} was disabled and signed out.` : "Saved.");
      } else {
        toast.error(typeof res.data?.detail === "string" ? res.data.detail : "Could not save.");
      }
    } catch {
      toast.error("Could not reach the server.");
    } finally {
      setBusy(false);
      setConfirm(null);
    }
  }

  return (
    <Panel
      id="users" title="Users" subtitle="newest first"
      actions={
        <>
          <label htmlFor="user-search" className="sr-only">Search users by email or name</label>
          <Input id="user-search" type="search" value={input} onChange={(e) => { setLoading(true); setInput(e.target.value); }} placeholder="Search email or name" className="h-9 w-56" autoComplete="off" />
        </>
      }
    >
      <PanelState loading={loading} error={error} empty={!loading && !error && users.length === 0} emptyText={query ? "No users match that search." : "No users yet."} onRetry={() => { setLoading(true); setReloadKey((k) => k + 1); }} />
      {users.length > 0 && !loading && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[820px] border-collapse text-[13px]">
            <caption className="sr-only">Users</caption>
            <thead>
              <tr className="text-left text-xs text-text-subtle">
                <th scope="col" className="px-[18px] py-2.5 font-medium">User</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Plan</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Status</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Joined</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Last login</th>
                <th scope="col" className="px-3 py-2.5 text-right font-medium">Questions</th>
                <th scope="col" className="px-[18px] py-2.5 text-right font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => {
                const self = u.id === me?.id;
                return (
                  <tr key={u.id} className="border-t border-divider">
                    <th scope="row" className="px-[18px] py-3 text-left font-normal">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium">{u.display_name || u.email}</span>
                        {u.role === "admin" && <Pill tone="brand">admin</Pill>}
                        {self && <Pill>you</Pill>}
                      </div>
                      <div className="font-mono text-xs break-all text-text-muted">{u.email}</div>
                    </th>
                    <td className="px-3 py-3">
                      <label className="sr-only" htmlFor={`plan-${u.id}`}>Plan for {u.email}</label>
                      <select id={`plan-${u.id}`} className={FIELD} value={u.plan} disabled={busy || self} onChange={(e) => patch(u, { plan: e.target.value })}>
                        {[...new Set([...PLANS, u.plan])].map((p) => <option key={p} value={p}>{p}</option>)}
                      </select>
                    </td>
                    <td className="px-3 py-3"><Pill tone={u.status === "active" ? "ok" : "danger"}>{u.status}</Pill></td>
                    <td className="px-3 py-3 text-text-2">{timeAgo(u.created_at)}</td>
                    <td className="px-3 py-3 text-text-2">{timeAgo(u.last_login_at)}</td>
                    <td className="px-3 py-3 text-right font-mono">{u.question_count}</td>
                    <td className="px-[18px] py-3 text-right">
                      {u.status === "active" ? (
                        <Button variant="outline" size="sm" disabled={busy || self} onClick={() => setConfirm(u)} aria-label={`Disable ${u.email}`} className="h-8 border-border-strong px-3">Disable</Button>
                      ) : (
                        <Button variant="outline" size="sm" disabled={busy} onClick={() => patch(u, { status: "active" })} aria-label={`Enable ${u.email}`} className="h-8 border-border-strong px-3">Enable</Button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {cursor && !loading && (
        <div className="border-t border-divider p-3 text-center">
          <Button variant="ghost" onClick={loadMore} disabled={more} className="h-9 px-4 text-[13px]">{more ? "Loading…" : "Load more"}</Button>
        </div>
      )}

      <Dialog open={confirm !== null} onOpenChange={(o) => !o && setConfirm(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Disable {confirm?.email}?</DialogTitle>
            <DialogDescription>They are signed out everywhere immediately and cannot sign in until you enable the account again. Their data is kept.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button disabled={busy} onClick={() => confirm && patch(confirm, { status: "disabled" })} className="h-10 border border-danger-border bg-danger-bg px-4 font-semibold text-danger-fg hover:bg-danger-bg/80">
              {busy ? "Disabling…" : "Disable account"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Panel>
  );
}
