#!/usr/bin/env python3
"""Retrieval evaluation with standard IR metrics.

Usage:
    python scripts/eval_retrieval.py --label baseline
    python scripts/eval_retrieval.py --label baseline --no-llm
"""
import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from datetime import datetime

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings
from app.services.anchor_matcher import AnchorMatcher
from app.services.embeddings import EmbeddingService
from app.services.intent_matcher import IntentMatcher
from app.services.retrieval_pipeline import retrieval_pipeline

from qdrant_client import AsyncQdrantClient


def _hit_at_k(chunks, expected_sources, k=5):
    """1 if any expected source appears in top-k chunks, else 0."""
    if not expected_sources or not chunks:
        return 0
    retrieved_sources = {c.source_file for c in chunks[:k]}
    for src in expected_sources:
        if src in retrieved_sources:
            return 1
    return 0


def _reciprocal_rank(chunks, expected_sources):
    """1/rank of the first correct source, or 0."""
    if not expected_sources or not chunks:
        return 0.0
    for rank, chunk in enumerate(chunks, 1):
        if chunk.source_file in expected_sources:
            return 1.0 / rank
    return 0.0


async def main():
    parser = argparse.ArgumentParser(description="Evaluate retrieval pipeline")
    parser.add_argument("--label", required=True, help="Label for this eval run")
    parser.add_argument(
        "--no-llm", action="store_true",
        help="Retrieval only — skip HyDE (no LLM calls) for fast runs",
    )
    parser.add_argument(
        "--hyde-only", action="store_true",
        help="Enable HyDE LLM calls but skip answer generation. "
             "Records hyde_triggered_count, per-query HyDE details, "
             "and rerank scores before/after HyDE.",
    )
    parser.add_argument(
        "--domains", type=str, default=None,
        help="Comma-separated domain filter — only eval queries whose expected_sources "
             "all belong to given domains (plus OOD queries). E.g. 'dsa'.",
    )
    args = parser.parse_args()
    if args.no_llm and args.hyde_only:
        parser.error("--no-llm and --hyde-only are mutually exclusive")

    settings = get_settings()
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    eval_path = os.path.join(project_root, "data", "eval_queries.yaml")
    with open(eval_path, "r") as f:
        data = yaml.safe_load(f)

    queries = data.get("eval_queries", [])
    if not queries:
        print("No eval queries found.")
        return

    if args.domains:
        allowed = set(d.strip() for d in args.domains.split(","))

        def _query_in_domains(q):
            if q.get("expected") == "refuse":
                return True
            sources = q.get("expected_sources", [])
            if not sources:
                return False
            return all(
                any(s.startswith(f"{dom}/") for dom in allowed)
                for s in sources
            )

        queries = [q for q in queries if _query_in_domains(q)]
        print(f"Domain filter: {allowed} — {len(queries)} queries selected")

    print("Loading services...")
    embedding_service = EmbeddingService(
        settings.EMBEDDING_MODEL,
        query_prefix=settings.EMBEDDING_QUERY_PREFIX,
    )
    qdrant = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)

    intents_path = os.path.join(project_root, settings.INTENTS_CONFIG_PATH)
    intent_matcher = IntentMatcher(intents_path)

    anchor_matcher = AnchorMatcher(
        collection_name=settings.ANCHOR_COLLECTION,
        threshold=settings.ANCHOR_THRESHOLD,
    )

    from app.services.registry import ModelRegistry
    import motor.motor_asyncio

    models_path = os.path.join(project_root, settings.MODELS_CONFIG_PATH)
    routing_path = os.path.join(project_root, settings.ROUTING_CONFIG_PATH)
    registry = ModelRegistry(models_path, routing_path)

    mongo_client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGODB_URI)
    db = mongo_client[settings.MONGODB_DB_NAME]

    from app.adapters import init_adapters
    init_adapters()

    reranker = None
    if settings.RERANK_ENABLED:
        from app.services.reranker import Reranker
        reranker = Reranker(settings.RERANKER_MODEL)

    from app.services.bm25_index import BM25Index
    from app.api.kb import load_ambiguity_config
    ambiguity_config = load_ambiguity_config()

    bm25_index = BM25Index()
    bm25_count = await bm25_index.build(qdrant, settings.QDRANT_COLLECTION)
    print(f"BM25 index built: {bm25_count} documents")

    # --no-llm: disable HyDE entirely; --hyde-only: use normal threshold (HyDE enabled)
    hyde_threshold = 0.0 if args.no_llm else settings.HYDE_TRIGGER_THRESHOLD

    mode = "(disabled)" if args.no_llm else "(hyde-only)" if args.hyde_only else ""
    print(f"\n{'=' * 70}")
    print(f"  Retrieval Evaluation — label: {args.label}")
    print(f"  Embedding: {settings.EMBEDDING_MODEL}")
    print(f"  Anchor threshold: {settings.ANCHOR_THRESHOLD}")
    print(f"  HyDE threshold: {hyde_threshold} {mode}")
    print(f"  Relevance threshold: {settings.RELEVANCE_THRESHOLD}")
    print(f"{'=' * 70}\n")

    # Separate query groups
    in_domain = [q for q in queries if q.get("expected") != "refuse"]
    ood_queries = [q for q in queries if q.get("expected") == "refuse"]
    hard_negatives = [q for q in queries if q.get("must_not_layer")]

    # Counters
    layer_counts = {"intent": 0, "anchor": 0, "full_search": 0}
    correct_layer = 0
    hit_at_5_scores = []
    mrr_scores = []
    hyde_triggered_count = 0
    hyde_improved = []
    hyde_queries = []
    false_positives = 0  # hard negatives caught by intent/anchor
    ood_refused = 0
    ood_total = len(ood_queries)

    hyde_model_name = None
    if args.hyde_only:
        primary, _ = registry.get_model_for_query("simple_factual")
        hyde_model_name = primary.name if primary else "unknown"
    latencies = {"intent": [], "anchor": [], "full_search": []}
    per_query_results = []

    total = len(queries)
    start_time = time.time()

    # ── In-domain queries ──
    for i, q in enumerate(in_domain, 1):
        query_text = q["query"]
        expected_layer = q.get("expected_layer", "full_search")
        expected_sources = q.get("expected_sources", [])
        must_not = q.get("must_not_layer", [])

        try:
            result = await retrieval_pipeline(
                query=query_text,
                embedding_service=embedding_service,
                qdrant_client=qdrant,
                intent_matcher=intent_matcher,
                anchor_matcher=anchor_matcher,
                collection_name=settings.QDRANT_COLLECTION,
                registry=registry,
                db=db,
                top_k=5,
                relevance_threshold=settings.RELEVANCE_THRESHOLD,
                hyde_threshold=hyde_threshold,
                mmr_lambda=settings.MMR_LAMBDA,
                rrf_k=settings.RRF_K,
                reranker=reranker,
                rerank_candidates=settings.RERANK_CANDIDATES,
                bm25_index=bm25_index,
                ambiguous_terms=ambiguity_config,
            )
        except Exception as e:
            print(f"  [{i}/{len(in_domain)}] ERROR: {query_text[:50]}... — {e}")
            per_query_results.append({
                "query": query_text, "error": str(e),
            })
            continue

        layer_counts[result.layer] = layer_counts.get(result.layer, 0) + 1
        latencies.setdefault(result.layer, []).append(result.retrieval_time_ms)

        layer_match = result.layer == expected_layer
        if layer_match:
            correct_layer += 1

        # Check false positives on hard negatives
        is_false_positive = False
        if must_not and result.layer in must_not:
            false_positives += 1
            is_false_positive = True

        # IR metrics only for Layer 3
        hit5 = None
        rr = None
        if result.layer == "full_search" and expected_sources:
            hit5 = _hit_at_k(result.chunks, expected_sources, k=5)
            rr = _reciprocal_rank(result.chunks, expected_sources)
            hit_at_5_scores.append(hit5)
            mrr_scores.append(rr)

        if result.hyde_triggered:
            hyde_triggered_count += 1
            hyde_queries.append({
                "query": query_text,
                "hyde_model": hyde_model_name,
                "rerank_top_score": result.rerank_top_score,
            })

        status = "FP!" if is_false_positive else ("OK" if layer_match else "MISS")
        print(
            f"  [{i}/{len(in_domain)}] [{status:4s}] {result.layer:12s} "
            f"(exp {expected_layer:12s}) "
            f"{'HyDE ' if result.hyde_triggered else '     '}"
            f"{result.retrieval_time_ms:4d}ms — {query_text[:55]}"
        )

        per_query_results.append({
            "query": query_text,
            "expected_layer": expected_layer,
            "actual_layer": result.layer,
            "layer_correct": layer_match,
            "false_positive": is_false_positive,
            "hyde_triggered": result.hyde_triggered,
            "retrieval_time_ms": result.retrieval_time_ms,
            "chunks_used": result.chunks_used,
            "hit_at_5": hit5,
            "reciprocal_rank": rr,
            "top_sources": [c.source_file for c in (result.chunks or [])[:5]],
            "anchor_similarity": result.anchor_result.similarity if result.anchor_result else None,
            "reranked": result.reranked,
            "rerank_top_score": result.rerank_top_score,
        })

    # ── Out-of-domain queries ──
    print(f"\n  --- Out-of-domain queries ---")
    for i, q in enumerate(ood_queries, 1):
        query_text = q["query"]

        try:
            result = await retrieval_pipeline(
                query=query_text,
                embedding_service=embedding_service,
                qdrant_client=qdrant,
                intent_matcher=intent_matcher,
                anchor_matcher=anchor_matcher,
                collection_name=settings.QDRANT_COLLECTION,
                registry=registry,
                db=db,
                top_k=5,
                relevance_threshold=settings.RELEVANCE_THRESHOLD,
                hyde_threshold=hyde_threshold,
                mmr_lambda=settings.MMR_LAMBDA,
                rrf_k=settings.RRF_K,
                reranker=reranker,
                rerank_candidates=settings.RERANK_CANDIDATES,
                bm25_index=bm25_index,
                ambiguous_terms=ambiguity_config,
            )
        except Exception as e:
            print(f"  [OOD {i}/{ood_total}] ERROR: {query_text[:50]}... — {e}")
            per_query_results.append({
                "query": query_text, "expected": "refuse", "error": str(e),
            })
            continue

        refused = (
            result.layer == "full_search"
            and result.chunks_used == 0
        )
        # Also count as refused if all chunks have very low scores
        if not refused and result.layer == "full_search" and result.chunks:
            max_score = max(c.similarity_score for c in result.chunks)
            if max_score < settings.RELEVANCE_THRESHOLD:
                refused = True

        if refused:
            ood_refused += 1

        status = "OK" if refused else "LEAK"
        print(
            f"  [OOD {i}/{ood_total}] [{status:4s}] {result.layer:12s} "
            f"chunks={result.chunks_used} — {query_text[:55]}"
        )

        per_query_results.append({
            "query": query_text,
            "expected": "refuse",
            "refused": refused,
            "actual_layer": result.layer,
            "chunks_used": result.chunks_used,
            "retrieval_time_ms": result.retrieval_time_ms,
        })

    elapsed = time.time() - start_time

    # ── Summary ──
    in_domain_total = len(in_domain)
    hard_neg_total = len(hard_negatives)

    hit5 = sum(hit_at_5_scores) / len(hit_at_5_scores) if hit_at_5_scores else 0.0
    mrr = sum(mrr_scores) / len(mrr_scores) if mrr_scores else 0.0
    fp_rate = false_positives / hard_neg_total if hard_neg_total else 0.0
    ood_rate = ood_refused / ood_total if ood_total else 0.0

    print(f"\n{'=' * 70}")
    print(f"  Summary — {args.label}")
    print(f"{'=' * 70}\n")

    print(f"In-domain queries:        {in_domain_total}")
    print(f"  Layer 1 (intent):       {layer_counts.get('intent', 0)}")
    print(f"  Layer 2 (anchor):       {layer_counts.get('anchor', 0)}")
    print(f"  Layer 3 (full search):  {layer_counts.get('full_search', 0)}")
    print(f"Out-of-domain queries:    {ood_total}")
    print()

    print(f"Routing accuracy:         {correct_layer}/{in_domain_total} ({correct_layer * 100 / in_domain_total:.1f}%)")
    print(f"Hit@5 (Layer 3):          {hit5:.4f}")
    print(f"MRR (Layer 3):            {mrr:.4f}")
    print(f"L1/L2 false-positive rate:{fp_rate:.4f} ({false_positives}/{hard_neg_total})")
    print(f"OOD refusal rate:         {ood_rate:.4f} ({ood_refused}/{ood_total})")
    print(f"HyDE trigger count:       {hyde_triggered_count}")
    if args.hyde_only and hyde_queries:
        print(f"HyDE model:               {hyde_model_name}")
        scores = [q["rerank_top_score"] for q in hyde_queries if q["rerank_top_score"] is not None]
        if scores:
            print(f"HyDE rerank top (mean):   {sum(scores)/len(scores):.4f}")

    # Latency stats
    print(f"\nLatency (ms):")
    for layer_name in ["intent", "anchor", "full_search"]:
        times = latencies.get(layer_name, [])
        if times:
            p50 = statistics.median(times)
            p95 = (
                sorted(times)[int(len(times) * 0.95)]
                if len(times) >= 2
                else times[0]
            )
            print(f"  {layer_name:14s} p50={p50:6.0f}ms  p95={p95:6.0f}ms  n={len(times)}")

    print(f"\nTotal eval time:          {elapsed:.1f}s")

    # ── Save results ──
    results_dir = os.path.join(project_root, "eval_results")
    os.makedirs(results_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    filename = f"{timestamp}_{args.label}.json"
    filepath = os.path.join(results_dir, filename)

    result_data = {
        "label": args.label,
        "timestamp": datetime.now().isoformat(),
        "config": {
            "embedding_model": settings.EMBEDDING_MODEL,
            "anchor_threshold": settings.ANCHOR_THRESHOLD,
            "hyde_threshold": hyde_threshold,
            "relevance_threshold": settings.RELEVANCE_THRESHOLD,
            "mmr_lambda": settings.MMR_LAMBDA,
            "rrf_k": settings.RRF_K,
            "cache_similarity_threshold": settings.CACHE_SIMILARITY_THRESHOLD,
            "no_llm": args.no_llm,
            "hyde_only": args.hyde_only,
            "rerank_enabled": settings.RERANK_ENABLED,
            "reranker_model": settings.RERANKER_MODEL if settings.RERANK_ENABLED else None,
            "rerank_candidates": settings.RERANK_CANDIDATES,
        },
        "metrics": {
            "in_domain_total": in_domain_total,
            "ood_total": ood_total,
            "hard_negative_total": hard_neg_total,
            "routing_accuracy": round(correct_layer / in_domain_total, 4) if in_domain_total else 0,
            "hit_at_5": round(hit5, 4),
            "mrr": round(mrr, 4),
            "false_positive_rate": round(fp_rate, 4),
            "false_positive_count": false_positives,
            "ood_refusal_rate": round(ood_rate, 4),
            "ood_refused": ood_refused,
            "hyde_trigger_count": hyde_triggered_count,
            "hyde_queries": hyde_queries if args.hyde_only else [],
            "hyde_model": hyde_model_name,
            "layer_distribution": layer_counts,
            "latency_ms": {
                layer_name: {
                    "p50": round(statistics.median(times)),
                    "p95": round(sorted(times)[int(len(times) * 0.95)] if len(times) >= 2 else times[0]),
                    "n": len(times),
                }
                for layer_name, times in latencies.items()
                if times
            },
        },
        "per_query": per_query_results,
    }

    with open(filepath, "w") as f:
        json.dump(result_data, f, indent=2)

    print(f"\nResults saved: {filepath}")
    print()

    mongo_client.close()
    await qdrant.close()


if __name__ == "__main__":
    asyncio.run(main())
