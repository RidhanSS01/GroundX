import { describeRateLimit, type RateLimitBody } from "./rateLimit";

export function errorText(status: number, data: unknown, fallback: string): string {
  const body = (data ?? {}) as RateLimitBody;
  if (status === 429) return describeRateLimit(body, false);
  if (status === 503) return "The service is busy right now. Please try again in a moment.";
  if (typeof body.detail === "string") return body.detail;
  if (Array.isArray((data as { detail?: unknown })?.detail)) return "Please check the fields and try again.";
  return fallback;
}
