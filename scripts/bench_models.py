#!/usr/bin/env python3
"""Benchmark all enabled models on the same retrieved context.

Usage:
    python scripts/bench_models.py
    python scripts/bench_models.py --models groq-large,local-llama
    python scripts/bench_models.py --questions 4
"""
import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings
from app.services.embeddings import EmbeddingService
from app.services.retrieval_pipeline import retrieval_pipeline
from app.services.anchor_matcher import AnchorMatcher
from app.services.intent_matcher import IntentMatcher
from app.services.registry import ModelRegistry
from app.adapters import init_adapters, get_adapter

from qdrant_client import AsyncQdrantClient


BENCH_SYSTEM = (
    "You are a helpful assistant that answers questions about data structures "
    "and algorithms. Answer using ONLY the provided context documents."
)


async def main():
    parser = argparse.ArgumentParser(description="Benchmark LLM models")
    parser.add_argument("--models", help="Comma-separated model keys to test")
    parser.add_argument("--questions", type=int, default=8, help="Number of questions")
    args = parser.parse_args()

    settings = get_settings()
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    eval_path = os.path.join(project_root, "data", "eval_queries.yaml")
    with open(eval_path) as f:
        data = yaml.safe_load(f)

    all_queries = [
        q for q in data.get("eval_queries", [])
        if q.get("expected_layer") == "full_search" and q.get("expected") != "refuse"
    ]
    queries = all_queries[:args.questions]
    print(f"Using {len(queries)} Layer-3 questions for benchmarking")

    embedding_service = EmbeddingService(
        settings.EMBEDDING_MODEL, query_prefix=settings.EMBEDDING_QUERY_PREFIX,
    )
    qdrant = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)

    intents_path = os.path.join(project_root, settings.INTENTS_CONFIG_PATH)
    intent_matcher = IntentMatcher(intents_path)
    anchor_matcher = AnchorMatcher(
        collection_name=settings.ANCHOR_COLLECTION,
        threshold=settings.ANCHOR_THRESHOLD,
    )

    models_path = os.path.join(project_root, settings.MODELS_CONFIG_PATH)
    routing_path = os.path.join(project_root, settings.ROUTING_CONFIG_PATH)
    registry = ModelRegistry(models_path, routing_path)

    import motor.motor_asyncio
    mongo_client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGODB_URI)
    db = mongo_client[settings.MONGODB_DB_NAME]

    provider_registry = init_adapters(settings=settings)

    from app.services.reranker import Reranker
    from app.services.bm25_index import BM25Index

    reranker = Reranker(settings.RERANKER_MODEL) if settings.RERANK_ENABLED else None
    bm25_index = BM25Index()
    await bm25_index.build(qdrant, settings.QDRANT_COLLECTION)

    if args.models:
        model_keys = [m.strip() for m in args.models.split(",")]
    else:
        model_keys = list(registry.models.keys())

    # Filter to models whose provider is enabled
    model_keys = [
        k for k in model_keys
        if k in registry.models and provider_registry.is_enabled(registry.models[k].provider)
    ]
    print(f"Testing models: {', '.join(model_keys)}\n")

    # Step 1: retrieve chunks for each question once
    print("Retrieving context for each question...")
    question_contexts = []
    for q in queries:
        result = await retrieval_pipeline(
            query=q["query"],
            embedding_service=embedding_service,
            qdrant_client=qdrant,
            intent_matcher=intent_matcher,
            anchor_matcher=anchor_matcher,
            collection_name=settings.QDRANT_COLLECTION,
            registry=registry,
            db=db,
            top_k=5,
            relevance_threshold=settings.RELEVANCE_THRESHOLD,
            hyde_threshold=0.0,
            mmr_lambda=settings.MMR_LAMBDA,
            rrf_k=settings.RRF_K,
            reranker=reranker,
            rerank_candidates=settings.RERANK_CANDIDATES,
            bm25_index=bm25_index,
        )
        parts = []
        for i, c in enumerate(result.chunks or [], 1):
            parts.append(f"[Document {i} — {c.source_file}]\n{c.text}")
        context = "\n\n".join(parts)
        question_contexts.append({
            "query": q["query"],
            "context": context,
            "chunks_used": result.chunks_used,
        })
    print(f"  Retrieved context for {len(question_contexts)} questions\n")

    # Step 2: run each model
    results = {}
    answers = {}

    for model_key in model_keys:
        model = registry.models[model_key]
        adapter = get_adapter(model.provider)
        model_id = model.model_id

        print(f"{'─' * 60}")
        print(f"  {model_key} ({model.provider} / {model_id})")
        print(f"{'─' * 60}")

        successes = 0
        ttfts = []
        latencies = []
        token_counts = []
        model_answers = []

        for qc in question_contexts:
            messages = [
                {"role": "system", "content": BENCH_SYSTEM},
                {"role": "user", "content": f"Context:\n{qc['context']}\n\nQuestion: {qc['query']}"},
            ]

            try:
                t0 = time.perf_counter()
                response = await adapter.complete(messages, model_id, timeout=60)
                elapsed = round((time.perf_counter() - t0) * 1000)

                successes += 1
                latencies.append(elapsed)
                token_counts.append(response.output_tokens)
                tok_per_s = response.output_tokens / (elapsed / 1000) if elapsed > 0 else 0
                model_answers.append({
                    "query": qc["query"],
                    "answer": response.text[:500],
                    "latency_ms": elapsed,
                    "output_tokens": response.output_tokens,
                })

                print(f"  OK  {elapsed:5d}ms  {response.output_tokens:4d}tok  {tok_per_s:5.0f}t/s  {qc['query'][:50]}")

            except Exception as e:
                model_answers.append({
                    "query": qc["query"],
                    "error": str(e),
                })
                print(f"  ERR {type(e).__name__:20s}  {qc['query'][:50]}")

        results[model_key] = {
            "provider": model.provider,
            "model_id": model_id,
            "success_rate": successes / len(question_contexts) if question_contexts else 0,
            "p50_latency_ms": sorted(latencies)[len(latencies) // 2] if latencies else None,
            "avg_output_tokens": round(sum(token_counts) / len(token_counts)) if token_counts else 0,
            "avg_tok_per_s": round(
                sum(t / (l / 1000) for t, l in zip(token_counts, latencies) if l > 0) / len(latencies)
            ) if latencies else 0,
        }
        answers[model_key] = model_answers
        print()

    # Save results
    results_dir = os.path.join(project_root, "bench_results")
    os.makedirs(results_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M")

    json_path = os.path.join(results_dir, f"{timestamp}.json")
    with open(json_path, "w") as f:
        json.dump({"models": results, "answers": answers}, f, indent=2)

    md_path = os.path.join(results_dir, f"{timestamp}.md")
    with open(md_path, "w") as f:
        f.write(f"# Model Benchmark — {timestamp}\n\n")
        f.write("| Model | Provider | Success | p50 Latency | Avg Tokens | tok/s |\n")
        f.write("|---|---|---|---|---|---|\n")
        for mk, r in results.items():
            f.write(
                f"| {mk} | {r['provider']} | {r['success_rate']:.0%} | "
                f"{r['p50_latency_ms'] or 'N/A'}ms | {r['avg_output_tokens']} | "
                f"{r['avg_tok_per_s']} |\n"
            )
        f.write("\n---\n\n")
        for mk, ans_list in answers.items():
            f.write(f"## {mk}\n\n")
            for a in ans_list:
                f.write(f"**Q:** {a['query']}\n\n")
                if "error" in a:
                    f.write(f"**Error:** {a['error']}\n\n")
                else:
                    f.write(f"**A:** {a['answer']}\n\n")
            f.write("---\n\n")

    print(f"\n{'=' * 60}")
    print("  Summary")
    print(f"{'=' * 60}\n")
    print(f"{'Model':<25s} {'Success':>8s} {'p50 ms':>8s} {'tok/s':>8s}")
    print("-" * 55)
    for mk, r in results.items():
        print(
            f"{mk:<25s} {r['success_rate']:>7.0%} "
            f"{str(r['p50_latency_ms'] or 'N/A'):>8s} "
            f"{r['avg_tok_per_s']:>8d}"
        )

    print(f"\nResults: {json_path}")
    print(f"Answers: {md_path}")

    mongo_client.close()
    await qdrant.close()


if __name__ == "__main__":
    asyncio.run(main())
