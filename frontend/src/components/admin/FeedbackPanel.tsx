"use client";

import { Download } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Pill } from "@/components/ui/pill";
import { apiFetch, apiJson, jsonBody } from "@/lib/api";
import { routeText, type FeedbackItem } from "@/lib/admin";
import { timeAgo } from "@/lib/time";
import { FEEDBACK_REASONS } from "@/lib/types";
import { FIELD, Panel, PanelState } from "./Panel";
import TriageControls from "./TriageControls";

type Page = { items: FeedbackItem[]; next_cursor: string | null };

export default function FeedbackPanel({ onChanged }: { onChanged?: () => void }) {
  const [status, setStatus] = useState<"untriaged" | "triaged" | "">("untriaged");
  const [reason, setReason] = useState("");
  const [items, setItems] = useState<FeedbackItem[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loadingFor, setLoadingFor] = useState<string | null>("init");
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [reloadKey, setReloadKey] = useState(0);
  const [more, setMore] = useState(false);

  const query = `status=${status}&reason=${reason}&k=${reloadKey}`;
  const pathFor = useCallback((c: string | null) => {
    const p = new URLSearchParams({ limit: "10" });
    if (status) p.set("status", status);
    if (reason) p.set("reason", reason);
    if (c) p.set("cursor", c);
    return `/api/admin/feedback?${p}`;
  }, [status, reason]);

  useEffect(() => {
    let cancelled = false;
    apiJson<Page>(pathFor(null))
      .then((res) => {
        if (cancelled) return;
        if (res.ok) {
          setItems(res.data.items);
          setCursor(res.data.next_cursor);
          setError(null);
          setSelected(new Set());
        } else setError(`The server answered ${res.status}.`);
        setLoadingFor(null);
      })
      .catch(() => {
        if (cancelled) return;
        setError("Could not reach the server.");
        setLoadingFor(null);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  async function loadMore() {
    if (!cursor) return;
    setMore(true);
    const res = await apiJson<Page>(pathFor(cursor)).catch(() => null);
    if (res?.ok) {
      setItems((prev) => [...prev, ...res.data.items]);
      setCursor(res.data.next_cursor);
    } else toast.error("Could not load more.");
    setMore(false);
  }

  const toggle = (id: string) => setSelected((prev) => { const n = new Set(prev); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  async function exportSelected() {
    const ids = [...selected];
    try {
      const resp = await apiFetch("/api/admin/feedback/export", { method: "POST", ...jsonBody({ ids }) });
      if (!resp.ok) throw new Error(String(resp.status));
      const count = resp.headers.get("x-candidate-count") ?? "0";
      const name = /filename="([^"]+)"/.exec(resp.headers.get("content-disposition") ?? "")?.[1] ?? "eval-candidates.yaml";
      const url = URL.createObjectURL(await resp.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast.success(`Exported ${count} eval candidate${count === "1" ? "" : "s"}. Review them before adding to the eval set.`);
    } catch {
      toast.error("The export failed.");
    }
  }

  const update = (id: string, next: Pick<FeedbackItem, "status" | "admin_note">) => {
    setItems((prev) => (status && next.status !== status ? prev.filter((i) => i.query_id !== id) : prev.map((i) => (i.query_id === id ? { ...i, ...next } : i))));
    onChanged?.();
  };

  return (
    <Panel
      id="feedback" title="Feedback to triage" subtitle="thumbs-down, newest first"
      actions={
        <>
          <label className="sr-only" htmlFor="fb-status">Status</label>
          <select id="fb-status" className={FIELD} value={status} onChange={(e) => { setLoadingFor("x"); setStatus(e.target.value as typeof status); }}>
            <option value="untriaged">Untriaged</option><option value="triaged">Triaged</option><option value="">All</option>
          </select>
          <label className="sr-only" htmlFor="fb-reason">Reason</label>
          <select id="fb-reason" className={FIELD} value={reason} onChange={(e) => { setLoadingFor("x"); setReason(e.target.value); }}>
            <option value="">Any reason</option>
            {FEEDBACK_REASONS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
          </select>
          <Button variant="outline" onClick={exportSelected} disabled={selected.size === 0} className="h-9 gap-2 border-border-strong px-3 text-[13px]">
            <Download aria-hidden /> Export as eval candidates{selected.size ? ` (${selected.size})` : ""}
          </Button>
        </>
      }
    >
      <PanelState loading={loadingFor !== null} error={error} empty={items.length === 0 && loadingFor === null && !error} emptyText={status === "untriaged" ? "Nothing to triage. 🎉 No untriaged thumbs-down." : "No feedback matches."} onRetry={() => { setLoadingFor("x"); setReloadKey((k) => k + 1); }} />
      {items.length > 0 && loadingFor === null && (
        <ul>
          {items.map((f) => (
            <li key={f.query_id} className="border-t border-divider first:border-t-0">
              <details className="group">
                <summary className="flex cursor-pointer flex-col gap-1.5 px-4 py-3.5 hover:bg-card-2 sm:px-[18px]">
                  <span className="flex flex-wrap items-center gap-2">
                    <input
                      type="checkbox" checked={selected.has(f.query_id)} onChange={() => toggle(f.query_id)}
                      onClick={(e) => e.stopPropagation()} aria-label={`Select feedback: ${f.question ?? f.query_id}`} className="size-4 accent-[var(--accent)]"
                    />
                    <Pill tone="danger">{f.reason ?? "no reason"}</Pill>
                    <span className="font-mono text-[11px] text-text-muted">{routeText(f)}</span>
                    {f.status === "triaged" && <Pill tone="ok">triaged</Pill>}
                    <span className="ml-auto text-xs text-text-subtle">{timeAgo(f.created_at)} · {f.who}</span>
                  </span>
                  <span>{f.question ?? <em className="text-text-muted">question not found in the log</em>}</span>
                  {f.note && <span className="text-xs text-text-muted">{f.note}</span>}
                </summary>
                <div className="border-t border-divider bg-card px-4 py-3 sm:px-[18px]">
                  {f.answer_preview && <p className="text-sm text-text-2"><span className="text-xs text-text-subtle">Answer: </span>{f.answer_preview}</p>}
                  <TriageControls path={`/api/admin/feedback/${f.query_id}`} item={f} onChange={(next) => update(f.query_id, next)} />
                </div>
              </details>
            </li>
          ))}
        </ul>
      )}
      {cursor && (
        <div className="border-t border-divider p-3 text-center">
          <Button variant="ghost" onClick={loadMore} disabled={more} className="h-9 px-4 text-[13px]">{more ? "Loading…" : "Load more"}</Button>
        </div>
      )}
    </Panel>
  );
}
