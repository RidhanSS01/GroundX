import { buildStats, buildTrace, buildVoiceStats, type TraceStat } from "@/lib/trace";
import type { GatewayInfo, RetrievalInfo, VoiceMetrics } from "@/lib/types";
import { cn } from "@/lib/utils";

const TONE = {
  skip: "border-dashed border-trace-border text-text-muted",
  run: "border-solid border-trace-border text-text",
  final: "border-solid border-brand text-brand",
} as const;

function Stats({ stats }: { stats: TraceStat[] }) {
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      {stats.map((s) => (
        <div key={s.label} className="flex flex-col gap-0.5">
          <dt className="text-[11px] text-text-subtle">{s.label}</dt>
          <dd className="font-mono text-xs break-words">{s.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** "How this was answered": the layer path and the numbers behind it. Only fields the API sent. */
export default function TracePanel({ retrieval, gateway, voice, id }: {
  retrieval: RetrievalInfo | null; gateway: GatewayInfo | null; voice?: VoiceMetrics; id: string;
}) {
  const steps = buildTrace(retrieval);
  const stats = buildStats(retrieval, gateway);
  const voiceStats = buildVoiceStats(voice);
  if (steps.length === 0 && stats.length === 0) {
    return (
      <div id={id} className="rounded-xl border border-divider bg-panel p-4 text-xs text-text-muted">
        No routing details were recorded for this answer.
      </div>
    );
  }
  return (
    <div id={id} className="flex flex-col gap-3.5 rounded-xl border border-divider bg-panel p-4">
      {steps.length > 0 && (
        <ol className="flex flex-wrap items-center gap-2 font-mono text-xs" aria-label="Retrieval path">
          {steps.map((step, i) => (
            <li key={step.label} className="flex items-center gap-2">
              {i > 0 && <span aria-hidden className="text-trace-arrow">→</span>}
              <span className={cn("rounded-md border px-2 py-1", TONE[step.tone])}>{step.label}</span>
            </li>
          ))}
        </ol>
      )}
      {stats.length > 0 && <Stats stats={stats} />}
      {voiceStats.length > 0 && (
        <section aria-label="Voice timing" className="border-t border-divider pt-3.5">
          <Stats stats={voiceStats} />
        </section>
      )}
    </div>
  );
}
