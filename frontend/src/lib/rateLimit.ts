export interface RateLimitBody {
  error?: string;
  scope?: "burst" | "daily" | "concurrency" | "edge";
  retry_after_s?: number;
  detail?: string;
}

export function formatWait(seconds: number): string {
  const s = Math.max(1, Math.ceil(seconds));
  if (s < 90) return `${s} second${s === 1 ? "" : "s"}`;
  const m = Math.ceil(s / 60);
  if (m < 90) return `${m} minute${m === 1 ? "" : "s"}`;
  const h = Math.ceil(m / 60);
  return `${h} hour${h === 1 ? "" : "s"}`;
}

export function describeRateLimit(body: RateLimitBody | null, isGuest: boolean): string {
  const wait = formatWait(body?.retry_after_s ?? 30);
  switch (body?.scope) {
    case "daily":
      return `You have used today's question allowance. It resets in about ${wait}.${isGuest ? " Sign up for higher limits." : ""}`;
    case "concurrency":
      return "Another answer is still being written. Wait for it to finish, then ask again.";
    case "edge":
      return `Too many attempts. Try again in ${wait}.`;
    default:
      return `You are asking questions faster than your plan allows. Try again in ${wait}.${isGuest ? " Sign up for higher limits." : ""}`;
  }
}
