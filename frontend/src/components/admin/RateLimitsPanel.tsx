"use client";

import Link from "next/link";
import { Pill } from "@/components/ui/pill";
import { SCOPES, type KbCard, type RateLimitStats } from "@/lib/admin";
import { Panel, PanelState } from "./Panel";
import { useAdminData } from "./useAdminData";

export default function RateLimitsPanel() {
  const stats = useAdminData<RateLimitStats>("/api/admin/ratelimits?days=7");
  const kb = useAdminData<KbCard>("/api/admin/kb");
  const today = stats.data?.days.at(-1);
  const max = Math.max(1, ...SCOPES.map((s) => stats.data?.totals[s.key] ?? 0));

  return (
    <Panel id="limits" title="Rate limits" subtitle="429 responses by scope">
      <div className="flex flex-col gap-3.5 p-4 sm:px-[18px]">
        <PanelState loading={stats.loading} error={stats.error} onRetry={stats.reload} />
        {stats.data && (
          <>
            <table className="w-full text-[13px]">
              <caption className="sr-only">Denied requests by scope</caption>
              <thead>
                <tr className="text-left text-xs text-text-subtle">
                  <th scope="col" className="py-1.5 font-medium">Scope</th>
                  <th scope="col" className="py-1.5 font-medium">7 days</th>
                  <th scope="col" className="py-1.5 text-right font-medium">Today</th>
                </tr>
              </thead>
              <tbody>
                {SCOPES.map((s) => {
                  const total = stats.data!.totals[s.key];
                  return (
                    <tr key={s.key} className="border-t border-divider">
                      <th scope="row" className="py-2 pr-3 text-left font-normal" title={s.note}>{s.label}</th>
                      <td className="py-2 pr-3">
                        <div className="flex items-center gap-2.5">
                          <div className="h-1.5 w-full min-w-16 rounded-full bg-border" aria-hidden>
                            <div className="h-1.5 rounded-full bg-warning" style={{ width: `${(total / max) * 100}%` }} />
                          </div>
                          <span className="w-9 shrink-0 text-right font-mono text-xs text-text-2">{total}</span>
                        </div>
                      </td>
                      <td className="py-2 text-right font-mono text-xs text-text-2">{today?.[s.key] ?? 0}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="text-xs text-text-subtle">Burst = token bucket empty; daily = plan cap; concurrency = too many answers at once; edge = login, signup and other anonymous endpoints. Counts reset after 8 days.</p>
          </>
        )}

        <div className="flex flex-col gap-2 border-t border-divider pt-3.5">
          <h3 className="sr-only">Knowledge base</h3>
          <PanelState loading={kb.loading} error={kb.error} onRetry={kb.reload} />
          {kb.data && (
            <dl className="flex flex-col gap-2 text-[13px]">
              <div className="flex justify-between gap-3"><dt className="text-text-muted">Knowledge base</dt><dd className="font-mono">kb {kb.data.kb_version ? kb.data.kb_version.slice(0, 8) : "unknown"}</dd></div>
              <div className="flex justify-between gap-3">
                <dt className="text-text-muted">Unreviewed docs</dt>
                <dd className="font-mono"><Link href="/library" className={kb.data.unreviewed ? "text-warning underline underline-offset-3" : ""}>{kb.data.unreviewed} of {kb.data.documents}</Link></dd>
              </div>
              <div className="flex justify-between gap-3"><dt className="text-text-muted">Chaos mode</dt><dd><Pill tone={kb.data.chaos.enabled ? "danger" : "neutral"}>{kb.data.chaos.enabled ? "on" : "off"}</Pill></dd></div>
              <div className="flex justify-between gap-3"><dt className="text-text-muted">Environment</dt><dd className="font-mono">{kb.data.env}{kb.data.llm_mode !== "real" ? ` · llm ${kb.data.llm_mode}` : ""}</dd></div>
            </dl>
          )}
        </div>
      </div>
    </Panel>
  );
}
