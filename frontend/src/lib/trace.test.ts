import { describe, expect, it } from "vitest";
import { buildStats, buildTrace, buildVoiceStats, layerBadge } from "./trace";

const labels = (r: Parameters<typeof buildTrace>[0]) => buildTrace(r).map((s) => s.label);

describe("buildTrace", () => {
  it("shows the full Layer-3 path with only the numbers the API sent", () => {
    expect(labels({ layer: "full_search", anchor_best_similarity: 0.87, candidates: 40, rerank_top_score: 0.94, chunks_used: 5 })).toEqual([
      "L1 intent · miss", "L2 anchor · miss · best 0.87", "L3 hybrid · 40 candidates", "rerank · top 0.94", "MMR · 5 chunks",
    ]);
  });

  it("omits a field rather than inventing it", () => {
    expect(labels({ layer: "full_search" })).toEqual(["L1 intent · miss", "L2 anchor · miss", "L3 hybrid"]);
    expect(labels({ layer: "full_search", candidates: 0, chunks_used: 0 })).not.toContain("L3 hybrid · 0 candidates");
  });

  it("marks the steps: skipped layers dashed, the last step highlighted", () => {
    const steps = buildTrace({ layer: "full_search", rerank_top_score: 0.9, chunks_used: 5 });
    expect(steps.map((s) => s.tone)).toEqual(["skip", "skip", "run", "run", "final"]);
  });

  it("handles intent, anchor, cache and refusal", () => {
    expect(labels({ layer: "intent" })).toEqual(["L1 intent · hit"]);
    expect(labels({ layer: "anchor", similarity: 0.951 })).toEqual(["L1 intent · miss", "L2 anchor · hit · 0.95"]);
    expect(labels({ layer: "cache", cache_hit: true })).toEqual(["cache · hit"]);
    expect(labels({ layer: "full_search", refused: true, rerank_top_score: 0.01 }).slice(-1)).toEqual(["refused · nothing relevant"]);
    expect(buildTrace(null)).toEqual([]);
  });
});

describe("buildStats", () => {
  it("lists model, first token, fallback, HyDE and cache, total", () => {
    const stats = buildStats(
      { layer: "full_search", hyde_triggered: false },
      { query_type: "default", final_model: "groq-large", ttft_ms: 412, was_fallback: false, total_ms: 1684 },
    );
    expect(Object.fromEntries(stats.map((s) => [s.label, s.value]))).toEqual({
      Model: "groq-large", "First token": "412 ms", Fallback: "none", "HyDE · cache": "no · miss", Total: "1.7 s",
    });
  });

  it("names the models that failed before a fallback answered", () => {
    const stats = buildStats(
      { layer: "full_search" },
      { query_type: "default", final_model: "gemini-flash-lite", was_fallback: true, attempted: [
        { model: "groq-large", provider: "groq", outcome: "RateLimitedError" }, { model: "gemini-flash-lite", provider: "gemini", outcome: "success" },
      ] },
    );
    expect(stats.find((s) => s.label === "Fallback")?.value).toBe("groq-large");
  });

  it("shows nothing it was not given", () => {
    expect(buildStats(null, null)).toEqual([]);
    expect(buildStats({ layer: "intent" }, { query_type: "intent", final_model: null }).map((s) => s.label)).toEqual([]);
  });
});

describe("layerBadge", () => {
  it("labels the cheap layers", () => {
    expect(layerBadge({ layer: "intent" })).toEqual({ label: "Layer 1 · intent", tone: "plain" });
    expect(layerBadge({ layer: "anchor" })).toEqual({ label: "Layer 2 · curated · no LLM call", tone: "accent" });
    expect(layerBadge({ layer: "cache", cache_hit: true })).toEqual({ label: "Cache hit", tone: "plain" });
    expect(layerBadge({ layer: "full_search" })).toBeNull();
    expect(layerBadge(null)).toBeNull();
  });
});

describe("buildVoiceStats", () => {
  const METRICS = {
    ttfa_ms: 2876, endpoint_ms: 600, stt_ms: 352, stt_model: "whisper", rewrite_ms: null, retrieval_ms: 410,
    llm_first_token_ms: 900, first_sentence_ready_ms: 120, tts_first_chunk_ms: 480,
  };

  it("puts time to first audio first and leaves out stages that did not run", () => {
    const stats = buildVoiceStats(METRICS);
    expect(stats[0]).toEqual({ label: "Time to first audio", value: "2.9 s" });
    expect(stats.map((s) => s.label)).not.toContain("Rewrite");
    expect(stats).toContainEqual({ label: "Speech to text", value: "352 ms" });
  });

  it("is empty for typed answers and for answers that were never spoken", () => {
    expect(buildVoiceStats(undefined)).toEqual([]);
    expect(buildVoiceStats({ ...METRICS, ttfa_ms: null })).toEqual([]);
  });
});
