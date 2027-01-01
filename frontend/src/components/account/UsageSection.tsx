"use client";

import { useEffect, useState } from "react";
import { Skeleton } from "@/components/ui/skeleton";
import { apiJson } from "@/lib/api";
import { formatDay } from "@/lib/time";
import type { Usage } from "@/lib/types";
import Section, { Notice } from "./Section";

export function UsageBars({ history, limit }: { history: { date: string; used: number }[]; limit: number }) {
  const scale = Math.max(limit, ...history.map((h) => h.used), 1);
  return (
    <ul aria-label="Units used per day, last 7 days" className="flex flex-col gap-1.5">
      {history.map((h, i) => (
        <li key={h.date} className="flex items-center gap-3 text-sm">
          <span className="w-12 shrink-0 text-text-muted">{i === history.length - 1 ? "Today" : formatDay(h.date)}</span>
          <span className="h-2 flex-1 rounded-full bg-border" aria-hidden>
            <span className="block h-2 rounded-full bg-brand" style={{ width: `${Math.min(100, (h.used / scale) * 100)}%` }} />
          </span>
          <span className="w-14 shrink-0 text-right font-mono text-xs text-text-2">{h.used} units</span>
        </li>
      ))}
    </ul>
  );
}

export default function UsageSection() {
  const [usage, setUsage] = useState<Usage | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    apiJson<Usage>("/api/me/usage", { noRefresh: true })
      .then((res) => {
        if (cancelled) return;
        if (res.ok) setUsage(res.data);
        else setFailed(true);
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <Section
      id="usage" title="Usage"
      description="A cached or instant answer costs 1 unit; a full answer costs 5. Your allowance refills over the day and resets at midnight UTC."
    >
      {failed && <Notice tone="error">Usage is unavailable right now.</Notice>}
      {!usage && !failed && <Skeleton className="h-28 bg-card-2" role="status" aria-label="Loading usage" />}
      {usage && usage.unlimited && <p className="text-sm">Your <span className="font-medium">{usage.plan}</span> plan has no limits.</p>}
      {usage && !usage.unlimited && (
        <>
          <dl className="grid gap-4 sm:grid-cols-3">
            <div><dt className="text-xs text-text-muted">Plan</dt><dd className="font-mono text-lg capitalize">{usage.plan}</dd></div>
            <div><dt className="text-xs text-text-muted">Used today</dt><dd className="font-mono text-lg">{usage.daily?.used ?? 0} / {usage.daily?.limit ?? 0}</dd></div>
            <div>
              <dt className="text-xs text-text-muted">Available right now</dt>
              <dd className="font-mono text-lg">{Math.floor(usage.bucket?.tokens ?? 0)} / {usage.bucket?.capacity ?? 0}</dd>
            </div>
          </dl>
          {usage.history && usage.history.length > 0 && <UsageBars history={usage.history} limit={usage.daily?.limit ?? 0} />}
        </>
      )}
    </Section>
  );
}
