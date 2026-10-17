#!/usr/bin/env python3
"""Sweep thresholds and report precision/coverage tradeoffs.

Usage:
    python scripts/calibrate_thresholds.py
"""
import asyncio
import os
import sys

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings
from app.services.anchor_matcher import AnchorMatcher
from app.services.embeddings import EmbeddingService
from app.services.intent_matcher import IntentMatcher
from app.services.reranker import Reranker
from app.services.hybrid_search import semantic_search, keyword_search, reciprocal_rank_fusion

from qdrant_client import AsyncQdrantClient


async def main():
    settings = get_settings()
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    eval_path = os.path.join(project_root, "data", "eval_queries.yaml")
    with open(eval_path, "r") as f:
        data = yaml.safe_load(f)
    queries = data.get("eval_queries", [])

    print("Loading services...")
    embedding_service = EmbeddingService(
        settings.EMBEDDING_MODEL,
        query_prefix=settings.EMBEDDING_QUERY_PREFIX,
    )
    qdrant = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
    reranker = Reranker(settings.RERANKER_MODEL) if settings.RERANK_ENABLED else None

    intents_path = os.path.join(project_root, settings.INTENTS_CONFIG_PATH)
    intent_matcher = IntentMatcher(intents_path)

    # Separate query groups
    anchor_expected = [q for q in queries if q.get("expected_layer") == "anchor"]
    hard_negatives = [q for q in queries if q.get("must_not_layer")]
    ood_queries = [q for q in queries if q.get("expected") == "refuse"]
    full_search_expected = [
        q for q in queries
        if q.get("expected_layer") == "full_search" and not q.get("must_not_layer")
    ]

    # ── 1. Anchor threshold sweep ──
    print(f"\n{'=' * 70}")
    print("  1. ANCHOR THRESHOLD SWEEP (0.80 → 0.95)")
    print(f"{'=' * 70}\n")

    # Precompute anchor similarities for all relevant queries
    anchor_queries = anchor_expected + hard_negatives + full_search_expected
    anchor_sims = []
    for q in anchor_queries:
        query_embedding = embedding_service.embed_query(q["query"])
        hits = await qdrant.query_points(
            collection_name=settings.ANCHOR_COLLECTION,
            query=query_embedding,
            limit=1,
            with_payload=True,
        )
        sim = hits.points[0].score if hits.points else 0.0
        must_not = q.get("must_not_layer", [])
        is_anchor_expected = q.get("expected_layer") == "anchor"
        anchor_sims.append({
            "query": q["query"],
            "sim": sim,
            "is_anchor_expected": is_anchor_expected,
            "is_hard_negative": bool(must_not),
            "must_not_anchor": "anchor" in must_not if must_not else False,
        })

    print(f"  {'Threshold':>10s}  {'Anchor Hits':>12s}  {'Expected':>10s}  {'FP (hard neg)':>14s}  {'FP Rate':>8s}")
    print(f"  {'-' * 60}")

    best_anchor_threshold = 0.85
    for t_int in range(80, 96):
        t = t_int / 100.0
        hits = sum(1 for s in anchor_sims if s["is_anchor_expected"] and s["sim"] >= t)
        expected = len(anchor_expected)
        fps = sum(1 for s in anchor_sims if s["must_not_anchor"] and s["sim"] >= t)
        fp_total = sum(1 for s in anchor_sims if s["must_not_anchor"])
        fp_rate = fps / fp_total if fp_total else 0.0
        marker = " ← " if fps == 0 and hits > 0 else ""
        print(f"  {t:>10.2f}  {hits:>8d}/{expected:<3d}  {expected:>10d}  {fps:>10d}/{fp_total:<3d}  {fp_rate:>8.2%}{marker}")
        if fps == 0 and hits > 0:
            best_anchor_threshold = t

    print(f"\n  → Recommended anchor threshold: {best_anchor_threshold}")

    # ── 2. Reranker-based HyDE threshold sweep ──
    print(f"\n{'=' * 70}")
    print("  2. HYDE TRIGGER THRESHOLD SWEEP (rerank scores, 0.10 → 0.60)")
    print(f"{'=' * 70}\n")

    # Run retrieval + rerank for Layer 3 queries to get rerank scores
    layer3_queries = full_search_expected + [q for q in queries if q.get("expect_hyde")]
    rerank_scores = []
    for q in layer3_queries:
        query_text = q["query"]
        # Skip if would hit intent
        if intent_matcher.match(query_text):
            continue
        query_embedding = embedding_service.embed_query(query_text)
        # Check if would hit anchor at the recommended threshold
        hits = await qdrant.query_points(
            collection_name=settings.ANCHOR_COLLECTION,
            query=query_embedding, limit=1, with_payload=True,
        )
        if hits.points and hits.points[0].score >= best_anchor_threshold:
            continue

        sem = await semantic_search(query_embedding, qdrant, settings.QDRANT_COLLECTION, top_k=20)
        kw = await keyword_search(query_text, qdrant, settings.QDRANT_COLLECTION, top_k=20)
        fused = reciprocal_rank_fusion(sem, kw, k=settings.RRF_K, top_n=20)
        if reranker and fused:
            scored = await reranker.rerank(query_text, fused)
            top_score = scored[0][1] if scored else 0.0
        else:
            top_score = fused[0].similarity_score if fused else 0.0

        expect_hyde = q.get("expect_hyde", False)
        rerank_scores.append({
            "query": query_text,
            "top_rerank_score": top_score,
            "expect_hyde": expect_hyde,
            "expected_sources": q.get("expected_sources", []),
        })

    print(f"  {'Threshold':>10s}  {'Triggers':>10s}  {'Expected HyDE':>14s}  {'Trigger Rate':>13s}")
    print(f"  {'-' * 55}")

    for t_int in range(10, 65, 5):
        t = t_int / 100.0
        triggers = sum(1 for s in rerank_scores if s["top_rerank_score"] < t)
        expected_triggers = sum(1 for s in rerank_scores if s["expect_hyde"])
        total = len(rerank_scores)
        rate = triggers / total if total else 0.0
        print(f"  {t:>10.2f}  {triggers:>6d}/{total:<3d}  {expected_triggers:>14d}  {rate:>13.2%}")

    # ── 3. Relevance/refusal threshold sweep ──
    print(f"\n{'=' * 70}")
    print("  3. RELEVANCE/REFUSAL THRESHOLD SWEEP (rerank scores)")
    print(f"{'=' * 70}\n")

    # Get rerank scores for OOD queries
    ood_rerank_scores = []
    for q in ood_queries:
        query_text = q["query"]
        query_embedding = embedding_service.embed_query(query_text)
        sem = await semantic_search(query_embedding, qdrant, settings.QDRANT_COLLECTION, top_k=20)
        kw = await keyword_search(query_text, qdrant, settings.QDRANT_COLLECTION, top_k=20)
        fused = reciprocal_rank_fusion(sem, kw, k=settings.RRF_K, top_n=20)
        if reranker and fused:
            scored = await reranker.rerank(query_text, fused)
            top_score = scored[0][1] if scored else 0.0
        else:
            top_score = fused[0].similarity_score if fused else 0.0
        ood_rerank_scores.append(top_score)

    # Also get rerank scores for in-domain Layer 3 queries
    in_domain_scores = [s["top_rerank_score"] for s in rerank_scores]

    print(f"  {'Threshold':>10s}  {'OOD Refused':>12s}  {'In-domain Refused':>18s}")
    print(f"  {'-' * 45}")

    best_relevance = 0.4
    for t_int in range(10, 75, 5):
        t = t_int / 100.0
        ood_refused = sum(1 for s in ood_rerank_scores if s < t)
        in_refused = sum(1 for s in in_domain_scores if s < t)
        marker = " ← " if ood_refused == len(ood_rerank_scores) and in_refused == 0 else ""
        print(
            f"  {t:>10.2f}  {ood_refused:>8d}/{len(ood_rerank_scores):<3d}  "
            f"{in_refused:>14d}/{len(in_domain_scores):<3d}{marker}"
        )
        if ood_refused == len(ood_rerank_scores) and in_refused == 0:
            best_relevance = t

    print(f"\n  → Recommended relevance threshold: {best_relevance}")

    # ── 4. Cache threshold sweep ──
    print(f"\n{'=' * 70}")
    print("  4. CACHE SIMILARITY THRESHOLD SWEEP")
    print(f"{'=' * 70}\n")

    # Build paraphrase pairs (should match) and near-miss pairs (should not)
    same_pairs = [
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
    ]

    different_pairs = [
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
    ]

    same_sims = []
    for q1, q2 in same_pairs:
        e1 = embedding_service.embed_query(q1)
        e2 = embedding_service.embed_query(q2)
        import numpy as np
        sim = float(np.dot(e1, e2) / (np.linalg.norm(e1) * np.linalg.norm(e2) + 1e-10))
        same_sims.append(sim)

    diff_sims = []
    for q1, q2 in different_pairs:
        e1 = embedding_service.embed_query(q1)
        e2 = embedding_service.embed_query(q2)
        sim = float(np.dot(e1, e2) / (np.linalg.norm(e1) * np.linalg.norm(e2) + 1e-10))
        diff_sims.append(sim)

    print(f"  Same-question pairs:  min={min(same_sims):.4f}  max={max(same_sims):.4f}  avg={sum(same_sims)/len(same_sims):.4f}")
    print(f"  Diff-question pairs:  min={min(diff_sims):.4f}  max={max(diff_sims):.4f}  avg={sum(diff_sims)/len(diff_sims):.4f}")
    print()

    print(f"  {'Threshold':>10s}  {'Same Hits':>10s}  {'Diff FP':>10s}")
    print(f"  {'-' * 35}")

    best_cache = 0.92
    for t_int in range(85, 99):
        t = t_int / 100.0
        same_hits = sum(1 for s in same_sims if s >= t)
        diff_fps = sum(1 for s in diff_sims if s >= t)
        marker = " ← " if diff_fps == 0 and same_hits > 0 else ""
        print(f"  {t:>10.2f}  {same_hits:>6d}/{len(same_sims):<3d}  {diff_fps:>6d}/{len(diff_sims):<3d}{marker}")
        if diff_fps == 0 and same_hits > 0:
            best_cache = t

    print(f"\n  → Recommended cache threshold: {best_cache}")

    # ── Summary ──
    print(f"\n{'=' * 70}")
    print("  RECOMMENDED THRESHOLDS")
    print(f"{'=' * 70}")
    print(f"  ANCHOR_THRESHOLD = {best_anchor_threshold}")
    print(f"  RELEVANCE_THRESHOLD = {best_relevance} (on rerank score)")
    print(f"  CACHE_SIMILARITY_THRESHOLD = {best_cache}")
    print(f"  (HyDE threshold: inspect sweep above and choose manually)")
    print()

    await qdrant.close()


if __name__ == "__main__":
    asyncio.run(main())
