import type { RetrievalInfo } from "./types";

export function routePath(r: RetrievalInfo | null | undefined): string {
  if (!r) return "";
  if (r.cache_hit || r.layer === "cache") return "cache hit (answer cached from an earlier L3 search)";
  if (r.layer === "intent") return "L1 hit";
  const best =
    r.anchor_best_similarity != null ? ` (best ${r.anchor_best_similarity.toFixed(2)})` : "";
  if (r.layer === "anchor") {
    const sim = r.similarity != null ? ` (${r.similarity.toFixed(2)})` : "";
    return `L1 miss → L2 hit${sim}`;
  }
  const path = `L1 miss → L2 miss${best} → L3`;
  return r.refused ? `${path} → refused` : path;
}

export function formatMs(ms: number | null | undefined): string {
  if (ms == null) return "—";
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}
