import { formatStats, statsNote, type PublicStats } from "@/lib/publicStats";

export default function StatsStrip({ stats }: { stats: PublicStats["eval"] }) {
  const items = formatStats(stats);
  return (
    <section aria-label="Measured results" className="border-y border-divider bg-panel">
      <div className="mx-auto grid max-w-[1200px] grid-cols-2 gap-6 px-4 py-9 sm:px-6 lg:grid-cols-4">
        {items.map((s) => (
          <div key={s.label} className="flex flex-col gap-1">
            <span className="font-mono text-[26px] font-medium tracking-tight sm:text-[28px]">{s.value}</span>
            <span className="text-[13px] text-text-muted">{s.label}</span>
          </div>
        ))}
      </div>
      <p className="mx-auto max-w-[1200px] px-4 pb-6 text-xs text-text-subtle sm:px-6">{statsNote(stats)}</p>
    </section>
  );
}
