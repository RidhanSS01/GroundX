"use client";

import { useAuth } from "@/components/AuthProvider";

export default function UsageCard() {
  const { usage, user } = useAuth();
  if (!usage) return null;
  const plan = user ? (usage.plan === "admin" ? "Admin plan" : "Free plan") : "Guest";
  if (usage.unlimited) {
    return (
      <div className="flex flex-col gap-1 rounded-xl border border-divider bg-card p-3">
        <div className="flex justify-between text-xs"><span className="text-text-muted">Today&apos;s usage</span><span className="font-mono">Unlimited</span></div>
        <div className="text-[11px] text-text-subtle">{plan}</div>
      </div>
    );
  }
  const used = usage.daily?.used ?? 0;
  const limit = usage.daily?.limit ?? 1;
  const pct = Math.min(100, Math.round((used / limit) * 100));
  return (
    <div className="flex flex-col gap-2 rounded-xl border border-divider bg-card p-3">
      <div className="flex justify-between text-xs">
        <span className="text-text-muted">Today&apos;s usage</span>
        <span className="font-mono">{used} / {limit} units</span>
      </div>
      <div
        role="progressbar" aria-label="Daily usage" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}
        className="h-1 rounded-sm bg-border"
      >
        <div className="h-1 rounded-sm bg-brand" style={{ width: `${pct}%` }} />
      </div>
      <div className="text-[11px] text-text-subtle">{plan} · resets 00:00 UTC</div>
    </div>
  );
}
