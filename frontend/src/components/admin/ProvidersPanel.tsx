"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";
import { Pill } from "@/components/ui/pill";
import { apiJson } from "@/lib/api";
import {
  circuitLabel, circuitTone, compactLimits, formatMs, usageText, type ModelInfo, type ProviderInfo,
} from "@/lib/admin";
import { Panel, PanelState } from "./Panel";
import { useAdminData } from "./useAdminData";

export default function ProvidersPanel() {
  const providers = useAdminData<{ providers: ProviderInfo[]; rate_limiter: { fail_open_count: number | null } }>("/api/admin/providers");
  const models = useAdminData<{ models: ModelInfo[] }>("/api/admin/models");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  async function reload() {
    setBusy(true);
    try {
      const res = await apiJson<{ models_count: number; routes_count: number; providers_enabled: number }>("/api/admin/reload-config", { method: "POST" });
      if (res.ok) {
        toast.success(`Config reloaded: ${res.data.models_count} models, ${res.data.routes_count} routes, ${res.data.providers_enabled} providers enabled.`);
        providers.reload();
        models.reload();
        setOpen(false);
      } else {
        toast.error("Reload failed: the config did not validate. Check the server log.");
      }
    } catch {
      toast.error("Reload failed: could not reach the server.");
    } finally {
      setBusy(false);
    }
  }

  const rows = providers.data?.providers ?? [];
  const byProvider = new Map<string, ModelInfo[]>();
  for (const m of models.data?.models ?? []) byProvider.set(m.provider, [...(byProvider.get(m.provider) ?? []), m]);

  return (
    <Panel
      id="providers" title="Provider health" subtitle="circuit state, requests this minute and today, first-token latency (EWMA)"
      actions={
        <Dialog open={open} onOpenChange={setOpen}>
          <DialogTrigger render={<Button variant="outline" className="h-9 border-border-strong px-3 text-[13px]" />}>Reload config</DialogTrigger>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Reload configuration?</DialogTitle>
              <DialogDescription>
                Re-reads models, routing and providers from disk. If the new files fail validation nothing changes. Circuit state and quota counters are kept.
              </DialogDescription>
            </DialogHeader>
            <DialogFooter>
              <Button onClick={reload} disabled={busy} className="h-10 bg-brand px-4 font-semibold text-on-brand hover:bg-brand/90">{busy ? "Reloading…" : "Reload"}</Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      }
    >
      <PanelState loading={providers.loading} error={providers.error} empty={rows.length === 0 && !providers.loading} emptyText="No providers configured." onRetry={providers.reload} />
      {rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px] border-collapse text-[13px]">
            <caption className="sr-only">Provider health</caption>
            <thead>
              <tr className="text-left text-xs text-text-subtle">
                <th scope="col" className="px-[18px] py-2.5 font-medium">Provider</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Circuit</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Requests / min</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Requests today</th>
                <th scope="col" className="px-3 py-2.5 font-medium">First token</th>
                <th scope="col" className="px-[18px] py-2.5 font-medium">Last error</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => {
                const own = byProvider.get(p.provider) ?? [];
                return (
                  <tr key={p.provider} className="border-t border-divider align-top">
                    <th scope="row" className="px-[18px] py-3 text-left font-normal">
                      <div className="flex flex-wrap items-center gap-2 font-mono text-[13px]">
                        {p.provider}
                        {!p.enabled && <Pill tone="danger">disabled{p.disabled_reason ? `: ${p.disabled_reason}` : ""}</Pill>}
                      </div>
                      <ul className="mt-1 space-y-0.5 text-xs text-text-muted">
                        {own.map((m) => (
                          <li key={m.name}>
                            <span className="font-mono">{m.name}</span> · {compactLimits(m.limits)}
                            {!m.available && <span className="text-warning"> · unavailable</span>}
                          </li>
                        ))}
                      </ul>
                    </th>
                    <td className="px-3 py-3"><Pill tone={circuitTone(p.circuit.status)}>{circuitLabel(p.circuit.status)}</Pill></td>
                    <td className="px-3 py-3 font-mono text-text-2">{usageText(p.quota_usage?.rpm_used, p.limits.rpm)}</td>
                    <td className="px-3 py-3 font-mono text-text-2">{usageText(p.quota_usage?.rpd_used, p.limits.rpd)}</td>
                    <td className="px-3 py-3 font-mono text-text-2">{formatMs(p.ewma_ttft_ms || null)}      {/* 0 means "no sample yet", not "instant" */}</td>
                    <td className="px-[18px] py-3 font-mono text-xs text-text-muted">{p.circuit.last_error ?? "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {providers.data?.rate_limiter.fail_open_count ? (
        <p className="border-t border-divider px-[18px] py-3 text-xs text-warning">
          The rate limiter let {providers.data.rate_limiter.fail_open_count} signed-in requests through while Redis was unavailable.
        </p>
      ) : null}
    </Panel>
  );
}
