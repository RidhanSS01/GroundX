import type { ConversationSummary } from "./types";

export type GroupLabel = "Today" | "Yesterday" | "Previous 7 days" | "Older";
export const GROUP_ORDER: GroupLabel[] = ["Today", "Yesterday", "Previous 7 days", "Older"];

const DAY_MS = 86_400_000;

function startOfDay(d: Date): number {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
}

/** Calendar-day buckets in the viewer's local time. Input order (newest first) is preserved. */
/** ISO timestamps without an offset are UTC (what the API sends); `new Date` would read them as local. */
export function parseServerDate(value: string | Date): Date {
  if (value instanceof Date) return value;
  return new Date(/(Z|[+-]\d\d:?\d\d)$/.test(value) ? value : `${value}Z`);
}

export function groupLabel(updatedAt: string | Date, now: Date = new Date()): GroupLabel {
  const days = Math.round((startOfDay(now) - startOfDay(parseServerDate(updatedAt))) / DAY_MS);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days <= 7) return "Previous 7 days";
  return "Older";
}

export function groupConversations(
  conversations: ConversationSummary[],
  now: Date = new Date(),
): { label: GroupLabel; items: ConversationSummary[] }[] {
  const buckets = new Map<GroupLabel, ConversationSummary[]>();
  for (const c of conversations) {
    const label = groupLabel(c.updated_at, now);
    buckets.set(label, [...(buckets.get(label) ?? []), c]);
  }
  return GROUP_ORDER.filter((label) => buckets.has(label)).map((label) => ({ label, items: buckets.get(label)! }));
}
