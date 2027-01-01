"use client";

import Link from "next/link";
import { useState } from "react";
import { Pill } from "@/components/ui/pill";
import type { KbReportItem } from "@/lib/admin";
import { timeAgo } from "@/lib/time";
import { FIELD, Panel, PanelState } from "./Panel";
import TriageControls from "./TriageControls";
import { useAdminData } from "./useAdminData";

const REASONS = ["incorrect", "outdated", "unclear", "missing"];

export default function KbReportsPanel() {
  const [status, setStatus] = useState<"untriaged" | "triaged" | "">("untriaged");
  const [reason, setReason] = useState("");
  const p = new URLSearchParams({ limit: "25" });
  if (status) p.set("status", status);
  if (reason) p.set("reason", reason);
  const { data, error, loading, reload } = useAdminData<{ items: KbReportItem[]; next_cursor: string | null }>(`/api/admin/kb-reports?${p}`);
  const [overrides, setOverrides] = useState<Record<string, Pick<KbReportItem, "status" | "admin_note">>>({});
  const items = (data?.items ?? []).map((i) => ({ ...i, ...overrides[i.id] })).filter((i) => !status || i.status === status);

  return (
    <Panel
      id="kb-reports" title="Library reports" subtitle="problems readers reported on documents"
      actions={
        <>
          <label className="sr-only" htmlFor="kr-status">Status</label>
          <select id="kr-status" className={FIELD} value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
            <option value="untriaged">Untriaged</option><option value="triaged">Triaged</option><option value="">All</option>
          </select>
          <label className="sr-only" htmlFor="kr-reason">Reason</label>
          <select id="kr-reason" className={FIELD} value={reason} onChange={(e) => setReason(e.target.value)}>
            <option value="">Any reason</option>
            {REASONS.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </>
      }
    >
      <PanelState loading={loading} error={error} empty={items.length === 0 && !loading && !error} emptyText="No reports match." onRetry={reload} />
      {items.length > 0 && (
        <ul>
          {items.map((r) => (
            <li key={r.id} className="border-t border-divider first:border-t-0">
              <details>
                <summary className="flex cursor-pointer flex-col gap-1.5 px-4 py-3.5 hover:bg-card-2 sm:px-[18px]">
                  <span className="flex flex-wrap items-center gap-2">
                    <Pill tone="warn">{r.reason}</Pill>
                    {r.status === "triaged" && <Pill tone="ok">triaged</Pill>}
                    <span className="ml-auto text-xs text-text-subtle">{timeAgo(r.created_at)} · {r.who}</span>
                  </span>
                  <span>{r.title || r.topic} <span className="font-mono text-xs text-text-muted">{r.domain}/{r.topic}</span></span>
                  {r.note && <span className="text-xs text-text-muted">{r.note}</span>}
                </summary>
                <div className="border-t border-divider bg-card px-4 py-3 sm:px-[18px]">
                  <Link href={`/library/${r.domain}/${r.topic}`} className="text-sm text-brand underline underline-offset-3">Open the document</Link>
                  <TriageControls path={`/api/admin/kb-reports/${r.id}`} item={r} onChange={(next) => setOverrides((prev) => ({ ...prev, [r.id]: next }))} />
                </div>
              </details>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
