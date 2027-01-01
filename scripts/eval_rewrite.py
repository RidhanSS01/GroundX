#!/usr/bin/env python3
"""Evaluate follow-up query rewriting on data/eval_conversations.yaml.

For each conversation the follow-up is retrieved two ways, both through the real Layer-3 pipeline
(intent and anchor layers are bypassed so every question is compared on the same retrieval):
  without  the raw follow-up
  with     what the system does: rewrite it when the trigger fires (a live LLM call through the gateway's
           `rewrite` route), otherwise use it as is
Reports follow-up Hit@5 and MRR for both, skip accuracy (did the trigger decide as expected), and each rewrite.

Needs the LLM, Qdrant, Redis and Mongo running. Saves eval_results/<timestamp>_<label>.json.

Usage:
    cd backend && PYTHONPATH=. python ../scripts/eval_rewrite.py [--label rewrite]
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

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class NoIntent:
    def match(self, *a, **k):
        return None


class NoAnchor:
    async def match_with_best(self, *a, **k):
        return None, None


def score(chunks, expected):
    """(hit@5, reciprocal rank) over the final chunks' source files."""
    for rank, c in enumerate(chunks[:5], 1):
        if c.source_file in expected:
            return 1.0, 1.0 / rank
    return 0.0, 0.0


async def main():
    parser = argparse.ArgumentParser(description="Evaluate query rewriting")
    parser.add_argument("--label", default="rewrite")
    parser.add_argument("--path", default=os.path.join(ROOT, "data", "eval_conversations.yaml"))
    args = parser.parse_args()

    import motor.motor_asyncio
    import redis.asyncio as aioredis
    from qdrant_client import AsyncQdrantClient

    from app.adapters import init_adapters
    from app.core.config import get_settings
    from app.services import rewrite as rw
    from app.services.bm25_index import BM25Index
    from app.services.embeddings import EmbeddingService
    from app.services.gateway import EWMATracker, gateway_complete
    from app.services.gateway.circuit_breaker import CircuitBreaker
    from app.services.gateway.quota import QuotaTracker
    from app.services.gateway.router import Router
    from app.services.registry import ModelRegistry
    from app.services.reranker import Reranker
    from app.services.retrieval_pipeline import retrieval_pipeline

    settings = get_settings()
    cfg = rw.load_rewrite_config(os.path.join(ROOT, "config", "rewrite.yaml"))
    conversations = yaml.safe_load(open(args.path, encoding="utf-8"))["conversations"]

    qdrant = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
    embedding = EmbeddingService(settings.EMBEDDING_MODEL, query_prefix=settings.EMBEDDING_QUERY_PREFIX)
    registry = ModelRegistry(
        os.path.join(ROOT, settings.MODELS_CONFIG_PATH), os.path.join(ROOT, settings.ROUTING_CONFIG_PATH),
    )
    providers = init_adapters(settings=settings)
    redis = aioredis.from_url(settings.REDIS_URL)
    db = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGODB_URI)[settings.MONGODB_DB_NAME]
    ewma = EWMATracker(alpha=settings.EWMA_ALPHA)
    router = Router(
        model_registry=registry, provider_registry=providers,
        circuit_breaker=CircuitBreaker(settings.CB_FAILURE_THRESHOLD, settings.CB_COOLDOWN_S, settings.CB_MAX_COOLDOWN_S),
        quota_tracker=QuotaTracker(redis), ewma_tracker=ewma,
    )
    reranker = Reranker(settings.RERANKER_MODEL) if settings.RERANK_ENABLED else None
    bm25 = BM25Index()
    await bm25.build(qdrant, settings.QDRANT_COLLECTION)

    async def retrieve(query):
        result = await retrieval_pipeline(
            query=query, embedding_service=embedding, qdrant_client=qdrant,
            intent_matcher=NoIntent(), anchor_matcher=NoAnchor(), collection_name=settings.QDRANT_COLLECTION,
            registry=registry, db=db, top_k=settings.TOP_K, relevance_threshold=settings.RELEVANCE_THRESHOLD,
            hyde_threshold=0.0, mmr_lambda=settings.MMR_LAMBDA, rrf_k=settings.RRF_K, reranker=reranker,
            rerank_candidates=settings.RERANK_CANDIDATES, bm25_index=bm25,
        )
        return result.chunks

    last_trace: dict = {}

    async def complete(messages):
        last_trace.clear()
        response, _ = await gateway_complete(
            messages=messages, registry=registry, db=db, query_type="rewrite", router=router, ewma=ewma,
            deadline_s=8.0, trace=last_trace,
        )
        return response.text, response.model

    rows = []
    for conv in conversations:
        history = [(conv["turn1"]["question"], conv["turn1"]["answer"])]
        fu = conv["follow_up"]
        question, expected = fu["question"], set(fu["expected_sources"])
        should, reason = rw.decide(question, True, cfg)

        t0 = time.perf_counter()
        outcome = await rw.rewrite_question(question, history, cfg, complete=complete)
        rewrite_ms = round((time.perf_counter() - t0) * 1000)
        attempts = [dict(a) for a in last_trace.get("attempts", [])] if outcome.llm_called or outcome.skipped_reason else []
        last_trace.clear()

        raw_hit, raw_rr = score(await retrieve(question), expected)
        with_hit, with_rr = (raw_hit, raw_rr) if outcome.query == question else score(await retrieve(outcome.query), expected)
        rows.append({
            "id": conv["id"], "domain": conv["domain"], "follow_up": question, "expected_rewrite": fu["should_rewrite"],
            "trigger": should, "trigger_reason": reason, "rewritten_query": outcome.query if outcome.rewritten else None,
            "skipped_reason": outcome.skipped_reason, "llm_called": outcome.llm_called, "model": outcome.model,
            "rewrite_ms": rewrite_ms, "attempts": attempts, "raw": {"hit": raw_hit, "rr": raw_rr}, "with_rewrite": {"hit": with_hit, "rr": with_rr},
        })
        print(f"  {conv['id']:<34} trigger={str(should):<5} raw hit={raw_hit:.0f} rr={raw_rr:.2f} | "
              f"with hit={with_hit:.0f} rr={with_rr:.2f} | {outcome.query if outcome.rewritten else '(not rewritten: ' + str(outcome.skipped_reason) + ')'}")

    def agg(selected, key):
        n = len(selected)
        return (sum(r[key]["hit"] for r in selected) / n, sum(r[key]["rr"] for r in selected) / n) if n else (0.0, 0.0)

    dependent = [r for r in rows if r["expected_rewrite"]]
    standalone = [r for r in rows if not r["expected_rewrite"]]
    correct = sum(r["trigger"] == r["expected_rewrite"] for r in rows)
    summary = {
        "conversations": len(rows),
        "skip_accuracy": correct / len(rows),
        "all": {"without": agg(rows, "raw"), "with": agg(rows, "with_rewrite")},
        "dependent": {"n": len(dependent), "without": agg(dependent, "raw"), "with": agg(dependent, "with_rewrite")},
        "standalone": {"n": len(standalone), "without": agg(standalone, "raw"), "with": agg(standalone, "with_rewrite")},
        "llm_calls": sum(r["llm_called"] for r in rows),
        "failed_rewrites": [r["id"] for r in rows if (r["skipped_reason"] or "").startswith("failed")],
    }

    # Per-model latency and token use, to see why some rewrites are fast and some are not.
    by_model: dict = {}
    for r in rows:
        if not r["llm_called"]:
            continue
        ok = next((a for a in r["attempts"] if a.get("outcome") == "success"), {})
        m = by_model.setdefault(r["model"], {"n": 0, "ms": [], "out": [], "reasoning": []})
        m["n"] += 1
        m["ms"].append(r["rewrite_ms"])
        m["out"].append(ok.get("output_tokens", 0))
        m["reasoning"].append(ok.get("reasoning_tokens", 0))
    summary["by_model"] = {
        k: {"n": v["n"], "p50_ms": sorted(v["ms"])[len(v["ms"]) // 2], "min_ms": min(v["ms"]), "max_ms": max(v["ms"]),
            "mean_output_tokens": round(sum(v["out"]) / v["n"], 1), "mean_reasoning_tokens": round(sum(v["reasoning"]) / v["n"], 1)}
        for k, v in by_model.items()
    }

    print("\n| Follow-ups | n | Hit@5 without | Hit@5 with | MRR without | MRR with |\n|---|---|---|---|---|---|")
    for name, key, n in (("dependent", "dependent", len(dependent)), ("standalone (must skip)", "standalone", len(standalone)), ("all", "all", len(rows))):
        s = summary[key]
        print(f"| {name} | {n} | {s['without'][0]:.3f} | {s['with'][0]:.3f} | {s['without'][1]:.3f} | {s['with'][1]:.3f} |")
    print(f"\nSkip accuracy (trigger decided as expected): {correct}/{len(rows)}   LLM calls: {summary['llm_calls']}   failed rewrites: {summary['failed_rewrites'] or 'none'}")
    print("\nPer model (rewrite calls):")
    for k, v in summary["by_model"].items():
        print(f"  {k}: n={v['n']} p50={v['p50_ms']} ms (min {v['min_ms']}, max {v['max_ms']}) "
              f"output tokens {v['mean_output_tokens']}, reasoning tokens {v['mean_reasoning_tokens']}")
    print("\nRewrites:")
    for r in rows:
        if r["rewritten_query"]:
            print(f"  [{r['model']}, {r['rewrite_ms']} ms] {r['follow_up']!r}  ->  {r['rewritten_query']!r}")

    os.makedirs(os.path.join(ROOT, "eval_results"), exist_ok=True)
    out = os.path.join(ROOT, "eval_results", f"{datetime.now():%Y-%m-%d_%H%M}_{args.label}.json")
    json.dump({"label": args.label, "summary": summary, "rows": rows}, open(out, "w"), indent=2)
    print(f"\nSaved {out}")
    await qdrant.close()
    await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())
