import type { PillTone } from "@/components/ui/pill";

export interface Overview {
  range: "today" | "7d";
  since: string;
  questions: number;
  answered_without_llm: { count: number; share: number | null };
  fallback: { count: number; of: number; rate: number | null };
  thumbs_down: { count: number; untriaged: number };
  first_token_ms: { p50: number | null; p95: number | null; n: number };
  voice?: { questions: number; ttfa_ms: { p50: number | null; p95: number | null; n: number } };
}

export interface ProviderInfo {
  provider: string;
  enabled: boolean;
  disabled_reason: string | null;
  disabled_models: string[];
  limits: { rpm?: number; rpd?: number };
  circuit: { status: "closed" | "open" | "half_open"; consecutive_failures: number; open_until: number | null; last_error: string | null };
  quota_usage?: { rpm_used: number; rpd_used: number; blocked_until: number | null };
  ewma_ttft_ms?: number | null;
  ewma_latency_ms?: number | null;
}

export interface ModelInfo {
  name: string;
  provider: string;
  model_id: string;
  available: boolean;
  limits: { rpm?: number; rpd?: number; tpm?: number; tpd?: number };
}

export interface TriageFields {
  status: "untriaged" | "triaged";
  admin_note: string;
}

export interface FeedbackItem extends TriageFields {
  query_id: string;
  rating: "up" | "down";
  reason: string | null;
  note: string;
  created_at: string;
  question: string | null;
  answer_preview: string;
  layer: string | null;
  refused: boolean;
  top_rerank_score: number | null;
  who: string;
}

export interface KbReportItem extends TriageFields {
  id: string;
  domain: string;
  topic: string;
  title: string;
  reason: string;
  note: string;
  created_at: string;
  who: string;
}

export interface RateLimitStats {
  days: ({ date: string; total: number } & Record<"burst" | "daily" | "concurrency" | "edge" | "voice", number>)[];
  totals: Record<"burst" | "daily" | "concurrency" | "edge" | "voice" | "total", number>;
}

export interface AdminUser {
  id: string;
  email: string;
  display_name: string;
  created_at: string | null;
  last_login_at: string | null;
  plan: string;
  role: string;
  status: "active" | "disabled";
  email_verified: boolean;
  question_count: number;
}

export interface KbCard {
  kb_version: string;
  documents: number;
  reviewed: number;
  unreviewed: number;
  env: string;
  review_enabled: boolean;
  llm_mode: string;
  chaos: { enabled: boolean };
}

export const percent = (share: number | null | undefined, digits = 0): string =>
  share === null || share === undefined ? "—" : `${(share * 100).toFixed(digits)}%`;

export function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`;
}

export function circuitTone(status: string): PillTone {
  return status === "closed" ? "ok" : status === "half_open" ? "warn" : "danger";
}

export function circuitLabel(status: string): string {
  return status.toUpperCase();
}

/** "12 / 30" when a limit is known, otherwise just the count. */
export function usageText(used: number | undefined, limit: number | undefined): string {
  if (used === undefined) return "—";
  return limit ? `${used} / ${limit}` : String(used);
}

export function compactLimits(limits: ModelInfo["limits"]): string {
  const k = (n: number) => (n >= 1000 ? `${+(n / 1000).toFixed(1)}K` : String(n));
  const parts = [
    limits.rpm ? `${limits.rpm} rpm` : null, limits.tpm ? `${k(limits.tpm)} tpm` : null,
    limits.rpd ? `${k(limits.rpd)}/day` : null,
  ].filter(Boolean);
  return parts.length ? parts.join(" · ") : "no limits set";
}

export function routeText(item: Pick<FeedbackItem, "layer" | "refused" | "top_rerank_score">): string {
  const layer = item.layer === "full_search" ? "L3" : item.layer === "anchor" ? "L2" : item.layer === "intent" ? "L1" : item.layer ?? "?";
  const score = item.top_rerank_score === null || item.top_rerank_score === undefined ? "" : ` · top ${item.top_rerank_score.toFixed(2)}`;
  return `${item.refused ? "refused · " : ""}${layer}${score}`;
}

export const SCOPES = [
  { key: "burst", label: "Burst (bucket)", note: "token bucket was empty" },
  { key: "daily", label: "Daily cap", note: "plan allowance used up" },
  { key: "concurrency", label: "Concurrency", note: "too many answers streaming at once" },
  { key: "edge", label: "Edge", note: "login, signup, reports and other edge limits" },
  { key: "voice", label: "Voice", note: "daily voice seconds used up, or a second voice session" },
] as const;
