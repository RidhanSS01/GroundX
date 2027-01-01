import type { LogDetail, ResultData } from "./types";

export function logToResult(log: LogDetail): ResultData {
  const route = log.route ?? {};
  const retrieval = log.retrieval ?? {};
  return {
    answer: log.answer,
    partial: Boolean(log.partial),
    refused: Boolean(log.refused),
    sources: (retrieval.chunks ?? []).map((c) => ({
      source_file: c.source_file,
      chunk_id: c.chunk_id,
      domain: c.domain,
      heading_path: c.heading_path,
      similarity_score: c.rerank_score,
    })),
    retrieval: {
      layer: log.layer ?? route.layer ?? "full_search",
      refused: Boolean(log.refused),
      cache_hit: route.cache_hit,
      hyde_triggered: route.hyde_triggered,
      anchor_best_similarity: route.anchor_best_similarity,
      matched_pattern: route.matched_intent?.pattern,
      matched_question: route.matched_anchor?.question,
      similarity: route.matched_anchor?.similarity,
      rerank_top_score: retrieval.top_rerank_score,
      detected_domains: retrieval.detected_domains,
      retrieval_time_ms: retrieval.retrieval_time_ms,
    },
    gateway: log.gateway,
  };
}
