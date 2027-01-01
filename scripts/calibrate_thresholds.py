#!/usr/bin/env python3
"""Sweep thresholds against the eval set and the live index.

Rerank scores come from the real retrieval pipeline (intent/anchor stubbed out,
refusal and HyDE disabled) so they match what production computes.

Selection rules (stated so the sweep is not a black box):
  anchor    lowest 0.01-step threshold with 0 hard-negative false positives
  relevance midpoint between max OOD rerank score and min in-domain L3 score
            (if not separable: lowest threshold refusing every OOD query)
  hyde      not auto-picked; benefit cannot be measured with --no-llm
  cache     lowest 0.01-step threshold with 0 near-miss false hits

Usage:
    python scripts/calibrate_thresholds.py --label 6a2
"""
import argparse
import asyncio
import json
import os
import sys
from datetime import datetime

import numpy as np
import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings
from app.services.bm25_index import BM25Index
from app.services.embeddings import EmbeddingService
from app.services.reranker import Reranker
from app.services.retrieval_pipeline import retrieval_pipeline

from qdrant_client import AsyncQdrantClient


class _NoIntent:
    def match(self, *a, **k):
        return None


class _NoAnchor:
    async def match(self, *a, **k):
        return None


SAME_PAIRS = [
    ("What is binary search?", "Explain how binary search works"),
    ("What is a stack?", "Can you explain what a stack data structure is?"),
    ("Time complexity of merge sort", "What's the time complexity of merge sort?"),
    ("What is dynamic programming?", "Explain dynamic programming"),
    ("How does BFS work?", "Explain breadth-first search"),
    ("What is a linked list?", "Explain linked lists"),
    ("What is a hash map?", "Explain hash tables"),
    ("When to use a heap?", "When should I use a priority queue?"),
    ("What is a trie?", "Explain the trie data structure"),
    ("What is a graph?", "Explain graph data structures"),
    ("Compare BFS vs DFS", "Difference between BFS and DFS"),
    ("What is quicksort?", "Explain the quicksort algorithm"),
    ("What is a BST?", "What is a binary search tree?"),
    ("When to use DP?", "When should I use dynamic programming?"),
    ("What is Big-O?", "Explain Big-O notation"),
    ("Time complexity of DFS", "What is the time complexity of depth-first search?"),
    ("What is a queue?", "Explain the queue data structure"),
    ("Compare arrays vs linked lists", "Difference between arrays and linked lists"),
    ("What is greedy algorithm?", "Explain greedy algorithms"),
    ("What is backtracking?", "Explain backtracking in algorithms"),
    # databases / caching / messaging
    ("What is a database transaction?", "Explain what a transaction is in a database"),
    ("How does a SQL join work?", "Explain SQL joins"),
    ("What is database sharding?", "Explain how sharding splits a database"),
    ("What is write-through caching?", "Explain the write-through cache strategy"),
    ("How does Redis persistence work?", "Explain Redis RDB and AOF persistence"),
    ("What is a cache stampede?", "Explain the thundering herd problem in caching"),
    ("What is a consumer group in Kafka?", "Explain Kafka consumer groups"),
    ("What does at-least-once delivery mean?", "Explain at-least-once message delivery"),
    ("What is a dead letter queue?", "Explain dead-letter queues in messaging"),
    ("What is eventual consistency?", "Explain eventual consistency"),
]

DIFFERENT_PAIRS = [
    ("time complexity of binary search", "space complexity of binary search"),
    ("what is a stack?", "what is a queue?"),
    ("time complexity of BFS", "time complexity of DFS"),
    ("what is merge sort?", "what is quicksort?"),
    ("when to use a hash map?", "when to use a trie?"),
    ("binary search tree", "balanced binary tree"),
    ("what is dynamic programming?", "what is greedy algorithm?"),
    ("adjacency list", "adjacency matrix"),
    ("time complexity of Dijkstra", "time complexity of Bellman-Ford"),
    ("insertion sort", "selection sort"),
    ("what is a heap?", "what is a stack?"),
    ("BFS shortest path", "DFS connected components"),
    ("memoization", "tabulation"),
    ("time complexity", "space complexity"),
    ("linked list cycle detection", "linked list reversal"),
    ("merge sort stability", "quicksort performance"),
    ("Kruskal's algorithm", "Prim's algorithm"),
    ("prefix sum", "sliding window"),
    ("binary search on sorted array", "binary search on answer"),
    ("graph traversal", "graph shortest path"),
    # within non-DSA domains
    ("what is write-through caching?", "what is write-back caching?"),
    ("Redis RDB snapshots", "Redis AOF logging"),
    ("Kafka partitions", "Kafka consumer groups"),
    ("at-least-once delivery", "exactly-once delivery"),
    ("database replication", "database sharding"),
    ("optimistic locking", "pessimistic locking"),
    # cross-domain near misses (same words, different meaning)
    ("what is a queue data structure?", "what is a message queue?"),
    ("explain LRU eviction in a cache", "implement an LRU cache with a linked list"),
    ("what is a database index?", "how do array indexes work?"),
    ("what is a hash index in a database?", "what is a hash map?"),
    ("what is a heap in a priority queue?", "what is heap memory?"),
    ("how does partitioning work in Kafka?", "how does partitioning work in quicksort?"),
]


# CS topics the KB does not cover. Calibration probes only; not part of the eval set.
NEAR_DOMAIN_OOD = [
    "how do I write a Python decorator",
    "what is a Kubernetes pod",
    "explain the OAuth 2.0 authorization code flow",
    "how does TCP congestion control work",
    "what is gradient descent in machine learning",
    "how do React hooks work",
    "explain Docker image layers",
    "what is the difference between REST and GraphQL",
    "how does garbage collection work in Java",
    "how do I configure nginx as a reverse proxy",
    "what is a transformer in deep learning",
    "how does DNS resolution work",
]


def _cos(a, b):
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-10))


def _pct(sorted_vals, p):
    if not sorted_vals:
        return float("nan")
    i = min(len(sorted_vals) - 1, max(0, int(round(p * (len(sorted_vals) - 1)))))
    return sorted_vals[i]


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="calibration")
    args = parser.parse_args()

    settings = get_settings()
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    with open(os.path.join(project_root, "data", "eval_queries.yaml")) as f:
        queries = yaml.safe_load(f).get("eval_queries", [])

    print("Loading services...")
    emb = EmbeddingService(settings.EMBEDDING_MODEL, query_prefix=settings.EMBEDDING_QUERY_PREFIX)
    qdrant = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
    reranker = Reranker(settings.RERANKER_MODEL) if settings.RERANK_ENABLED else None
    bm25 = BM25Index()
    n_bm25 = await bm25.build(qdrant, settings.QDRANT_COLLECTION)
    print(f"Index: {settings.QDRANT_COLLECTION} ({n_bm25} chunks), "
          f"anchors: {settings.ANCHOR_COLLECTION}")

    anchor_expected = [q for q in queries if q.get("expected_layer") == "anchor"]
    hard_neg_anchor = [q for q in queries if "anchor" in (q.get("must_not_layer") or [])]
    l3_expected = [
        q for q in queries
        if q.get("expected_layer") == "full_search" and q.get("expected_sources")
    ]
    ood = [q for q in queries if q.get("expected") == "refuse"]

    summary = {
        "label": args.label,
        "timestamp": datetime.now().isoformat(),
        "index_chunks": n_bm25,
        "old": {
            "anchor": settings.ANCHOR_THRESHOLD,
            "relevance": settings.RELEVANCE_THRESHOLD,
            "hyde": settings.HYDE_TRIGGER_THRESHOLD,
            "cache": settings.CACHE_SIMILARITY_THRESHOLD,
        },
        "picked": {},
        "stats": {},
    }

    # ── 1. Anchor ──
    print(f"\n{'=' * 72}\n  1. ANCHOR THRESHOLD (raw top-1 cosine, {len(anchor_expected)} expected-anchor, "
          f"{len(hard_neg_anchor)} hard negatives, {len(l3_expected)} expected-L3)\n{'=' * 72}\n")

    async def top1(q):
        e = emb.embed_query(q)
        hits = await qdrant.query_points(
            collection_name=settings.ANCHOR_COLLECTION, query=e, limit=1, with_payload=False)
        return hits.points[0].score if hits.points else 0.0

    a_sims = [await top1(q["query"]) for q in anchor_expected]
    hn_sims = [await top1(q["query"]) for q in hard_neg_anchor]
    l3_sims = [await top1(q["query"]) for q in l3_expected]
    a_sorted = sorted(a_sims)
    print(f"  expected-anchor sims: min={a_sorted[0]:.4f} p10={_pct(a_sorted,.1):.4f} "
          f"median={_pct(a_sorted,.5):.4f} max={a_sorted[-1]:.4f}")
    print(f"  hard-negative sims:   max={max(hn_sims):.4f}   expected-L3 sims: max={max(l3_sims):.4f}\n")
    print(f"  {'thr':>5s}  {'anchor hits':>12s}  {'hard-neg FP':>12s}  {'exp-L3 over-match':>18s}")
    pick_anchor = None
    for t_int in range(80, 97):
        t = t_int / 100
        hits = sum(s >= t for s in a_sims)
        fps = sum(s >= t for s in hn_sims)
        over = sum(s >= t for s in l3_sims)
        if fps == 0 and pick_anchor is None:
            pick_anchor = t
        mark = "  <- current" if abs(t - settings.ANCHOR_THRESHOLD) < 1e-9 else ""
        print(f"  {t:>5.2f}  {hits:>8d}/{len(a_sims):<3d}  {fps:>8d}/{len(hn_sims):<3d}  {over:>14d}/{len(l3_sims):<3d}{mark}")
    summary["picked"]["anchor"] = pick_anchor
    summary["stats"]["anchor"] = {
        "expected_anchor_sim_min": round(a_sorted[0], 4),
        "expected_anchor_sim_p10": round(_pct(a_sorted, .1), 4),
        "expected_anchor_sim_median": round(_pct(a_sorted, .5), 4),
        "hard_negative_sim_max": round(max(hn_sims), 4),
        "hits_at_current": sum(s >= settings.ANCHOR_THRESHOLD for s in a_sims),
        "hits_at_pick": sum(s >= pick_anchor for s in a_sims) if pick_anchor else None,
        "expected_anchor_total": len(a_sims),
    }
    print(f"\n  -> lowest threshold with 0 hard-negative FP: {pick_anchor}")

    # ── L3 rerank scores via the real pipeline ──
    async def l3_run(q):
        r = await retrieval_pipeline(
            query=q["query"], embedding_service=emb, qdrant_client=qdrant,
            intent_matcher=_NoIntent(), anchor_matcher=_NoAnchor(),
            collection_name=settings.QDRANT_COLLECTION, registry=None, db=None,
            top_k=5, relevance_threshold=-1.0, hyde_threshold=-1.0,
            mmr_lambda=settings.MMR_LAMBDA, rrf_k=settings.RRF_K, reranker=reranker,
            rerank_candidates=settings.RERANK_CANDIDATES, bm25_index=bm25,
        )
        top = r.rerank_top_score if r.rerank_top_score is not None else 0.0
        hit = int(any(c.source_file in q.get("expected_sources", []) for c in r.chunks[:5]))
        return top, hit

    l3_runs = [await l3_run(q) for q in l3_expected]
    ood_scores = sorted([(await l3_run(q))[0] for q in ood])
    in_scores = sorted(s for s, _ in l3_runs)
    miss_scores = sorted(s for s, h in l3_runs if h == 0)

    # ── 2. HyDE ──
    print(f"\n{'=' * 72}\n  2. HYDE TRIGGER (top rerank score; {len(l3_runs)} in-domain L3 queries)\n{'=' * 72}\n")
    print(f"  in-domain top rerank: min={in_scores[0]:.4f} p10={_pct(in_scores,.1):.4f} "
          f"median={_pct(in_scores,.5):.4f}")
    print(f"  Hit@5 misses ({len(miss_scores)}): top rerank scores = {[round(s,4) for s in miss_scores]}\n")
    print(f"  {'thr':>5s}  {'triggers':>10s}  {'rate':>7s}  {'misses covered':>15s}")
    for t_int in range(5, 65, 5):
        t = t_int / 100
        trig = sum(s < t for s in in_scores)
        cov = sum(s < t for s in miss_scores)
        mark = "  <- current" if abs(t - settings.HYDE_TRIGGER_THRESHOLD) < 1e-9 else ""
        print(f"  {t:>5.2f}  {trig:>6d}/{len(in_scores):<3d}  {trig/len(in_scores):>6.1%}  "
              f"{cov:>11d}/{len(miss_scores):<3d}{mark}")
    summary["picked"]["hyde"] = None
    summary["stats"]["hyde"] = {
        "in_domain_min": round(in_scores[0], 4),
        "in_domain_p10": round(_pct(in_scores, .1), 4),
        "in_domain_median": round(_pct(in_scores, .5), 4),
        "miss_scores": [round(s, 4) for s in miss_scores],
        "triggers_at_current": sum(s < settings.HYDE_TRIGGER_THRESHOLD for s in in_scores),
        "in_domain_total": len(in_scores),
    }
    print("\n  -> not auto-picked (benefit needs an LLM-enabled run)")

    # ── 3. Relevance / refusal ──
    print(f"\n{'=' * 72}\n  3. RELEVANCE / REFUSAL (rerank score; {len(ood_scores)} OOD)\n{'=' * 72}\n")
    max_ood, min_in = ood_scores[-1], in_scores[0]
    print(f"  OOD top rerank:       min={ood_scores[0]:.4f} max={max_ood:.4f}")
    print(f"  in-domain top rerank: min={min_in:.4f} p5={_pct(in_scores,.05):.4f}")
    print(f"  gap (min in-domain - max OOD) = {min_in - max_ood:+.4f}\n")
    print(f"  {'thr':>6s}  {'OOD refused':>12s}  {'in-domain refused':>18s}")
    for t in [0.02, 0.05, 0.08, 0.10, 0.12, 0.15, 0.18, 0.20, 0.25, 0.30, 0.40]:
        o = sum(s < t for s in ood_scores)
        i = sum(s < t for s in in_scores)
        mark = "  <- current" if abs(t - settings.RELEVANCE_THRESHOLD) < 1e-9 else ""
        print(f"  {t:>6.2f}  {o:>8d}/{len(ood_scores):<3d}  {i:>14d}/{len(in_scores):<3d}{mark}")
    near_scores = []
    for text in NEAR_DOMAIN_OOD:
        s, _ = await l3_run({"query": text, "expected_sources": []})
        near_scores.append((s, text))
    near_scores.sort(reverse=True)
    print(f"\n  near-domain OOD probes ({len(near_scores)}, topics the KB does not cover):")
    for s, text in near_scores:
        print(f"      {s:.4f}  {text}")
    print(f"  {'thr':>6s}  {'near-domain refused':>20s}")
    for t in [0.05, 0.113, 0.15, 0.20, 0.25, 0.30, 0.40]:
        print(f"  {t:>6.3f}  {sum(s < t for s, _ in near_scores):>16d}/{len(near_scores)}")
    summary_near = {
        "n": len(near_scores),
        "max": round(near_scores[0][0], 4),
        "refused_at_current": sum(s < settings.RELEVANCE_THRESHOLD for s, _ in near_scores),
        "refused_at_0.113": sum(s < 0.113 for s, _ in near_scores),
    }
    print()
    if min_in > max_ood:
        pick_rel = round((min_in + max_ood) / 2, 3)
        why = "midpoint of clean gap"
    else:
        pick_rel = round(max_ood + 0.001, 3)
        why = "lowest value refusing every OOD query (no clean separation)"
    summary["picked"]["relevance"] = pick_rel
    summary["stats"]["relevance"] = {
        "ood_max": round(max_ood, 4), "in_domain_min": round(min_in, 4),
        "gap": round(min_in - max_ood, 4), "rule": why,
        "near_domain_probes": summary_near,
    }
    print(f"\n  -> {pick_rel} ({why})")

    # ── 4. Cache ──
    print(f"\n{'=' * 72}\n  4. CACHE SIMILARITY ({len(SAME_PAIRS)} paraphrase, {len(DIFFERENT_PAIRS)} near-miss pairs)\n{'=' * 72}\n")
    same = [_cos(emb.embed_query(a), emb.embed_query(b)) for a, b in SAME_PAIRS]
    diff = [_cos(emb.embed_query(a), emb.embed_query(b)) for a, b in DIFFERENT_PAIRS]
    print(f"  paraphrase sims: min={min(same):.4f} median={float(np.median(same)):.4f} max={max(same):.4f}")
    print(f"  near-miss sims:  min={min(diff):.4f} median={float(np.median(diff)):.4f} max={max(diff):.4f}")
    worst = sorted(zip(diff, DIFFERENT_PAIRS), reverse=True)[:3]
    for s, (a, b) in worst:
        print(f"      highest near-miss {s:.4f}: {a!r} / {b!r}")
    print(f"\n  {'thr':>5s}  {'paraphrase hits':>16s}  {'near-miss FP':>13s}")
    pick_cache = None
    for t_int in range(85, 99):
        t = t_int / 100
        h = sum(s >= t for s in same)
        fp = sum(s >= t for s in diff)
        if fp == 0 and pick_cache is None:
            pick_cache = t
        mark = "  <- current" if abs(t - settings.CACHE_SIMILARITY_THRESHOLD) < 1e-9 else ""
        print(f"  {t:>5.2f}  {h:>12d}/{len(same):<3d}  {fp:>9d}/{len(diff):<3d}{mark}")
    summary["picked"]["cache"] = pick_cache
    summary["stats"]["cache"] = {
        "paraphrase_min": round(min(same), 4), "near_miss_max": round(max(diff), 4),
        "paraphrase_hits_at_current": sum(s >= settings.CACHE_SIMILARITY_THRESHOLD for s in same),
        "near_miss_fp_at_current": sum(s >= settings.CACHE_SIMILARITY_THRESHOLD for s in diff),
        "pairs": [len(SAME_PAIRS), len(DIFFERENT_PAIRS)],
    }
    print(f"\n  -> lowest threshold with 0 near-miss FP: {pick_cache}")

    print(f"\n{'=' * 72}\n  SWEEP PICKS (nothing is applied by this script)\n{'=' * 72}")
    for k in ("anchor", "relevance", "hyde", "cache"):
        print(f"  {k:10s} old={summary['old'][k]}  sweep={summary['picked'][k]}")

    out_dir = os.path.join(project_root, "eval_results")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"{datetime.now():%Y-%m-%d_%H%M}_calibration_{args.label}.json")
    with open(out, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved: {out}\n")
    await qdrant.close()


if __name__ == "__main__":
    asyncio.run(main())
