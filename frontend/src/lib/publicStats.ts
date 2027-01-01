export interface PublicStats {
  eval: {
    label: string;
    date: string;
    question_count: number;
    hit_at_5: number;
    mrr: number | null;
    hard_negative_false_positives: { count: number; total: number };
    ood_refusal: { refused: number; total: number };
    fast_path: { count: number; of: number } | null;
  };
  domains: { id: string; display_name: string; description: string; doc_count: number }[];
  document_count: number;
}

export interface StatItem {
  value: string;
  label: string;
}

const pct = (part: number, whole: number) => `${Math.round((part / whole) * 100)}%`;

/** The landing page's measured numbers, formatted exactly from the API payload (no rounding up). */
export function formatStats(stats: PublicStats["eval"]): StatItem[] {
  const items: StatItem[] = [
    { value: stats.hit_at_5.toFixed(3), label: "Hit@5: a correct source is in the top 5" },
    {
      value: `${stats.hard_negative_false_positives.count} / ${stats.hard_negative_false_positives.total}`,
      label: "hard-negative false hits on the fast paths",
    },
    {
      value: stats.ood_refusal.total ? pct(stats.ood_refusal.refused, stats.ood_refusal.total) : "n/a",
      label: `out-of-scope questions refused (${stats.ood_refusal.refused} of ${stats.ood_refusal.total})`,
    },
  ];
  if (stats.fast_path) {
    items.push({
      value: pct(stats.fast_path.count, stats.fast_path.of),
      label: `of in-domain questions answered on the fast paths with no AI call (${stats.fast_path.count} of ${stats.fast_path.of})`,
    });
  }
  return items;
}

export function statsNote(stats: PublicStats["eval"]): string {
  return `Retrieval measured on the project's own ${stats.question_count}-question evaluation set (run "${stats.label}", ${stats.date}). Answer-quality grading is in progress.`;
}

/** The landing page's data, or null when the API cannot supply it: the page then leaves out the stats
 * strip and the document counts instead of showing stale or invented numbers. */
export async function loadStatsSafely(get: () => Promise<PublicStats | null>): Promise<PublicStats | null> {
  try {
    const stats = await get();
    return stats?.eval ? stats : null;
  } catch {
    return null;
  }
}
