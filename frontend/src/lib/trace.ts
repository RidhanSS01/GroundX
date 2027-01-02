import type { GatewayInfo, RetrievalInfo, VoiceMetrics } from "./types";
import { formatMs } from "./route";

export interface TraceStep {
  label: string;
  /** "skip" = a layer that did not answer (dashed), "run" = a step that ran, "final" = the last step. */
  tone: "skip" | "run" | "final";
}

/** Steps of "How this was answered", built only from fields the API actually sent. */
export function buildTrace(r: RetrievalInfo | null | undefined): TraceStep[] {
  if (!r) return [];
  if (r.cache_hit || r.layer === "cache") return [{ label: "cache · hit", tone: "final" }];
  const steps: TraceStep[] = [];
  const best = r.anchor_best_similarity != null ? ` · best ${r.anchor_best_similarity.toFixed(2)}` : "";

  if (r.layer === "intent") return [{ label: "L1 intent · hit", tone: "final" }];
  steps.push({ label: "L1 intent · miss", tone: "skip" });

  if (r.layer === "anchor") {
    const sim = r.similarity != null ? ` · ${r.similarity.toFixed(2)}` : "";
    steps.push({ label: `L2 anchor · hit${sim}`, tone: "final" });
    return steps;
  }
  steps.push({ label: `L2 anchor · miss${best}`, tone: "skip" });

  const cand = r.candidates ? ` · ${r.candidates} candidates` : "";
  steps.push({ label: `L3 hybrid${cand}`, tone: "run" });
  if (r.rerank_top_score != null) steps.push({ label: `rerank · top ${r.rerank_top_score.toFixed(2)}`, tone: "run" });
  if (r.refused) steps.push({ label: "refused · nothing relevant", tone: "final" });
  else if (r.chunks_used) steps.push({ label: `MMR · ${r.chunks_used} chunks`, tone: "final" });
  return steps;
}

export interface TraceStat {
  label: string;
  value: string;
}

export function buildStats(r: RetrievalInfo | null | undefined, g: GatewayInfo | null | undefined): TraceStat[] {
  const stats: TraceStat[] = [];
  if (g?.final_model) stats.push({ label: "Model", value: g.final_model });
  if (g?.ttft_ms != null) stats.push({ label: "First token", value: formatMs(g.ttft_ms) });
  if (g && g.final_model && g.was_fallback !== undefined) {
    const used = (g.attempted ?? []).filter((a) => a.outcome && a.outcome !== "success").map((a) => a.model);
    stats.push({ label: "Fallback", value: g.was_fallback ? (used.length ? used.join(", ") : "used") : "none" });
  }
  if (r && (r.layer === "full_search" || r.cache_hit || r.layer === "cache")) {
    const hyde = r.layer === "full_search" ? (r.hyde_triggered ? "yes" : "no") : null;
    const cache = r.cache_hit || r.layer === "cache" ? "hit" : "miss";
    stats.push({ label: hyde ? "HyDE · cache" : "Cache", value: hyde ? `${hyde} · ${cache}` : cache });
  }
  if (g?.total_ms != null) stats.push({ label: "Total", value: formatMs(g.total_ms) });
  return stats;
}

/** Where the time went between the end of the question and the first spoken word. */
export function buildVoiceStats(v: VoiceMetrics | undefined): TraceStat[] {
  if (!v || v.ttfa_ms == null) return [];
  const stages: [string, number | null][] = [
    ["Noticing you stopped", v.endpoint_ms],
    ["Speech to text", v.stt_ms],
    ["Rewrite", v.rewrite_ms],
    ["Retrieval", v.retrieval_ms],
    ["Model first token", v.llm_first_token_ms],
    ["First sentence", v.first_sentence_ready_ms],
    ["Text to speech", v.tts_first_chunk_ms],
  ];
  return [
    { label: "Time to first audio", value: formatMs(v.ttfa_ms) },
    ...stages.filter(([, ms]) => ms != null).map(([label, ms]) => ({ label, value: formatMs(ms) })),
  ];
}

export function layerBadge(r: RetrievalInfo | null | undefined): { label: string; tone: "plain" | "accent" } | null {
  if (!r) return null;
  if (r.cache_hit || r.layer === "cache") return { label: "Cache hit", tone: "plain" };
  if (r.layer === "intent") return { label: "Layer 1 · intent", tone: "plain" };
  if (r.layer === "anchor") return { label: "Layer 2 · curated · no LLM call", tone: "accent" };
  return null;
}
