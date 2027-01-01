const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["day", 86400], ["hour", 3600], ["minute", 60],
];

/** "5 minutes ago" / "yesterday" for an ISO timestamp; falls back to the date for old ones. */
export function timeAgo(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return "never";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "unknown";
  const seconds = Math.round((then - now) / 1000);        // negative: in the past
  const abs = Math.abs(seconds);
  if (abs < 45) return "just now";
  if (abs >= 7 * 86400) return new Date(then).toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" });
  const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  for (const [unit, size] of UNITS) {
    if (abs >= size) return rtf.format(Math.round(seconds / size), unit);
  }
  return rtf.format(Math.round(seconds / 60), "minute");
}

export function formatDay(isoDate: string): string {
  const d = new Date(`${isoDate}T00:00:00Z`);
  return Number.isNaN(d.getTime()) ? isoDate : d.toLocaleDateString("en-US", { weekday: "short", timeZone: "UTC" });
}
