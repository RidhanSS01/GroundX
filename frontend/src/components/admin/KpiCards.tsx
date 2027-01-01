"use client";

import { useState } from "react";
import { formatMs, percent, type Overview } from "@/lib/admin";
import { PanelState } from "./Panel";
import { useAdminData } from "./useAdminData";

export default function KpiCards() {
  const [range, setRange] = useState<"today" | "7d">("today");
  const { data, error, loading, reload } = useAdminData<Overview>(`/api/admin/overview?range=${range}`);
  const label = range === "today" ? "today" : "in the last 7 days";

  const cards = data && [
    { label: `Questions ${label}`, value: data.questions.toLocaleString("en-US"), note: "users and guests" },
    {
      label: "Answered without an LLM", value: percent(data.answered_without_llm.share),
      note: `${data.answered_without_llm.count} of ${data.questions}: cache, Layer 1, Layer 2, refusals`,
    },
    {
      label: "Fallback rate", value: percent(data.fallback.rate, 1),
      note: `${data.fallback.count} of ${data.fallback.of} model answers came from a later candidate`,
    },
    {
      label: "Thumbs down", value: String(data.thumbs_down.count),
      note: `${data.thumbs_down.untriaged} not yet triaged (all time)`,
    },
    {
      label: "Voice: time to first audio (p50 / p95)",
      value: data.voice ? `${formatMs(data.voice.ttfa_ms.p50)} / ${formatMs(data.voice.ttfa_ms.p95)}` : "— / —",
      note: data.voice?.ttfa_ms.n
        ? `from the end of speech to the first audio frame, ${data.voice.ttfa_ms.n} spoken answers`
        : `no spoken answers yet${data.voice?.questions ? ` (${data.voice.questions} voice questions)` : ""}`,
    },
    {
      label: "First token (p50 / p95)", value: `${formatMs(data.first_token_ms.p50)} / ${formatMs(data.first_token_ms.p95)}`,
      note: data.first_token_ms.n ? `from ${data.first_token_ms.n} streamed answers` : "no streamed answers yet",
    },
  ];

  return (
    <section aria-labelledby="overview-title" id="overview" className="scroll-mt-6">
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <h2 id="overview-title" className="text-[15px] font-semibold">Overview</h2>
        <div role="group" aria-label="Time range" className="ml-auto inline-flex overflow-hidden rounded-lg border border-border-strong text-sm">
          {(["today", "7d"] as const).map((r) => (
            <button
              key={r} type="button" aria-pressed={range === r} onClick={() => setRange(r)}
              className={`h-9 px-3.5 ${range === r ? "bg-card-2 font-medium text-text" : "text-text-muted hover:text-text"}`}
            >
              {r === "today" ? "Today" : "7 days"}
            </button>
          ))}
        </div>
      </div>
      {(loading || error) && <div className="rounded-xl border border-divider bg-panel"><PanelState loading={loading} error={error} onRetry={reload} /></div>}
      {cards && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
          {cards.map((c) => (
            <div key={c.label} className="flex min-w-0 flex-col gap-1 rounded-xl border border-divider bg-panel p-4">
              <span className="text-xs text-text-muted">{c.label}</span>
              <span className="font-mono text-[24px] font-medium tracking-tight break-words">{c.value}</span>
              <span className="text-xs text-text-subtle">{c.note}</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
