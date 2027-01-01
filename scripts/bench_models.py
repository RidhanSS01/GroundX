#!/usr/bin/env python3
"""Benchmark all enabled models on the same retrieved context, the way production calls them.

Each model answers the same Layer-3 questions using the production prompt builder and the
production reasoning / system-prompt settings. Calls are paced to each model's free-tier limits
(rpm / tpm from config/models.yaml) so rate limiting does not masquerade as model failure.

Per question the answer is streamed (answer TTFT, total time, tokens/sec). For the first
--usage-samples questions a non-streaming call also runs to read real usage (reasoning tokens).
Questions that still hit a rate limit after one wait-and-retry are counted as "RL", not as failures.

Usage:
    python scripts/bench_models.py
    python scripts/bench_models.py --models groq-large,local-llama
    python scripts/bench_models.py --questions 4 --usage-samples 2
"""
import argparse
import asyncio
import json
import os
import sys
import time
from collections import deque
from datetime import datetime

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from qdrant_client import AsyncQdrantClient

from app.adapters import get_adapter, init_adapters
from app.adapters.errors import RateLimitedError
from app.api.chat import _build_messages
from app.core.config import get_settings
from app.services.anchor_matcher import AnchorMatcher
from app.services.embeddings import EmbeddingService
from app.services.gateway.orchestrator import _build_reasoning_kwargs
from app.services.intent_matcher import IntentMatcher
from app.services.registry import ModelRegistry
from app.services.retrieval_pipeline import retrieval_pipeline

MAX_WAIT_S = 75.0
ANSWER_CHARS = 1500


class Pacer:
    """Sliding 60 s window over requests and tokens, from a model's configured limits."""

    def __init__(self, rpm: int | None, tpm: int | None):
        self.rpm, self.tpm = rpm, tpm
        self.window: deque[tuple[float, int]] = deque()

    def _prune(self, now: float):
        while self.window and now - self.window[0][0] >= 60:
            self.window.popleft()

    def delay(self, est_tokens: int) -> float:
        now = time.monotonic()
        self._prune(now)
        wait = 0.0
        if self.rpm and len(self.window) >= self.rpm:
            wait = max(wait, self.window[0][0] + 60 - now)
        if self.tpm:
            used = sum(t for _, t in self.window)
            if used + est_tokens > self.tpm and self.window:
                running = used
                for ts, tok in self.window:
                    running -= tok
                    if running + est_tokens <= self.tpm:
                        wait = max(wait, ts + 60 - now)
                        break
                else:
                    wait = max(wait, self.window[-1][0] + 60 - now)
        return max(0.0, wait)

    async def acquire(self, est_tokens: int):
        wait = self.delay(est_tokens)
        if wait > 0:
            await asyncio.sleep(wait + 0.25)
        self.window.append((time.monotonic(), est_tokens))


def median(values):
    return sorted(values)[len(values) // 2] if values else None


def est_tokens(text: str) -> int:
    return max(1, len(text) // 4)


async def stream_once(adapter, model_id, messages, **kw):
    t0 = time.perf_counter()
    ttft = None
    parts = []
    async for token in adapter.stream(messages, model_id, **kw):
        if ttft is None and token:
            ttft = round((time.perf_counter() - t0) * 1000)
        parts.append(token)
    total = round((time.perf_counter() - t0) * 1000)
    return "".join(parts), ttft, total


async def with_rate_limit_retry(pacer, tokens, call):
    """Pace, call, and on a short 429 wait once and retry. Returns (value, rate_limited)."""
    for attempt in range(2):
        await pacer.acquire(tokens)
        try:
            return await call(), False
        except RateLimitedError as exc:
            wait = exc.retry_after_s or 30.0
            if attempt == 1 or wait > MAX_WAIT_S:
                return None, True
            await asyncio.sleep(wait + 1)
    return None, True


async def bench_model(model_key, model, question_contexts, registry, usage_samples):
    adapter = get_adapter(model.provider)
    limits = model.limits or {}
    pacer = Pacer(limits.get("rpm"), limits.get("tpm"))
    reasoning = _build_reasoning_kwargs(model, registry.get_reasoning_effort_override("default"))
    base_kw = {"timeout": 90, "reasoning": reasoning, "system_prompt_mode": model.system_prompt_mode}
    headroom = model.reasoning_headroom
    log = lambda msg: print(f"[{model_key}] {msg}", flush=True)  # noqa: E731

    ttfts, totals, rates, reasoning_tokens, out_tokens = [], [], [], [], []
    successes = rate_limited = 0
    answers = []

    for i, qc in enumerate(question_contexts):
        messages = qc["messages"]
        est_in = est_tokens(" ".join(m["content"] for m in messages))
        reserve = est_in + 350 + headroom

        async def do_stream():
            return await stream_once(adapter, model.model_id, messages, **base_kw)

        try:
            outcome, limited = await with_rate_limit_retry(pacer, reserve, do_stream)
        except Exception as exc:
            answers.append({"query": qc["query"], "error": f"{type(exc).__name__}: {exc}"[:300]})
            log(f"ERR {type(exc).__name__}  {qc['query'][:50]}")
            continue
        if limited:
            rate_limited += 1
            answers.append({"query": qc["query"], "error": "rate limited (after retry)"})
            log(f"RL  {qc['query'][:50]}")
            continue

        text, ttft, total = outcome
        if not text.strip():
            answers.append({"query": qc["query"], "error": "empty answer"})
            log(f"ERR empty answer  {qc['query'][:50]}")
            continue

        successes += 1
        n_tokens = est_tokens(text)
        gen_ms = max(1, total - (ttft or 0))
        totals.append(total)
        if ttft is not None:
            ttfts.append(ttft)
        rates.append(n_tokens / (gen_ms / 1000))
        out_tokens.append(n_tokens)
        entry = {
            "query": qc["query"], "answer": text[:ANSWER_CHARS], "ttft_ms": ttft,
            "total_ms": total, "output_tokens_est": n_tokens,
        }

        if i < usage_samples:
            async def do_complete():
                return await adapter.complete(messages, model.model_id, **base_kw)

            try:
                resp, limited = await with_rate_limit_retry(pacer, reserve, do_complete)
                if resp is not None:
                    reasoning_tokens.append(resp.reasoning_tokens)
                    entry["usage"] = {
                        "input": resp.input_tokens, "output": resp.output_tokens,
                        "reasoning": resp.reasoning_tokens, "estimated": resp.tokens_estimated,
                    }
            except Exception as exc:
                log(f"usage call failed: {type(exc).__name__}")

        answers.append(entry)
        log(f"OK  ttft={ttft}ms total={total}ms ~{n_tokens}tok  {qc['query'][:50]}")

    n = len(question_contexts)
    summary = {
        "provider": model.provider,
        "model_id": model.model_id,
        "questions": n,
        "successes": successes,
        "rate_limited": rate_limited,
        "success_rate": successes / n if n else 0,
        "success_rate_excluding_rate_limited": successes / (n - rate_limited) if n - rate_limited else None,
        "p50_ttft_ms": median(ttfts),
        "p50_total_ms": median(totals),
        "avg_output_tokens_est": round(sum(out_tokens) / len(out_tokens)) if out_tokens else 0,
        "avg_tok_per_s": round(sum(rates) / len(rates)) if rates else 0,
        "avg_reasoning_tokens": round(sum(reasoning_tokens) / len(reasoning_tokens)) if reasoning_tokens else None,
        "reasoning_samples": len(reasoning_tokens),
    }
    return model_key, summary, answers


def fmt(v, suffix=""):
    return "n/a" if v is None else f"{v}{suffix}"


async def main():
    parser = argparse.ArgumentParser(description="Benchmark LLM models")
    parser.add_argument("--models", help="Comma-separated model keys to test")
    parser.add_argument("--questions", type=int, default=8, help="Number of questions")
    parser.add_argument("--usage-samples", type=int, default=2,
                        help="Questions that also get a non-streaming call for real token usage")
    args = parser.parse_args()

    settings = get_settings()
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    with open(os.path.join(root, "data", "eval_queries.yaml"), encoding="utf-8") as f:
        data = yaml.safe_load(f)
    queries = [
        q for q in data.get("eval_queries", [])
        if q.get("expected_layer") == "full_search" and q.get("expected") != "refuse"
    ][: args.questions]
    print(f"Using {len(queries)} Layer-3 questions for benchmarking")

    embedding_service = EmbeddingService(settings.EMBEDDING_MODEL, query_prefix=settings.EMBEDDING_QUERY_PREFIX)
    qdrant = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
    intent_matcher = IntentMatcher(os.path.join(root, settings.INTENTS_CONFIG_PATH))
    anchor_matcher = AnchorMatcher(collection_name=settings.ANCHOR_COLLECTION, threshold=settings.ANCHOR_THRESHOLD)
    registry = ModelRegistry(
        os.path.join(root, settings.MODELS_CONFIG_PATH), os.path.join(root, settings.ROUTING_CONFIG_PATH),
    )
    provider_registry = init_adapters(settings=settings)

    from app.services.bm25_index import BM25Index
    from app.services.reranker import Reranker

    reranker = Reranker(settings.RERANKER_MODEL) if settings.RERANK_ENABLED else None
    bm25_index = BM25Index()
    await bm25_index.build(qdrant, settings.QDRANT_COLLECTION)

    model_keys = [m.strip() for m in args.models.split(",")] if args.models else list(registry.models)
    model_keys = [
        k for k in model_keys
        if k in registry.models and registry.models[k].available
        and provider_registry.is_enabled(registry.models[k].provider)
    ]
    print(f"Testing models: {', '.join(model_keys)}\n")

    print("Retrieving context for each question...")
    question_contexts = []
    for q in queries:
        result = await retrieval_pipeline(
            query=q["query"], embedding_service=embedding_service, qdrant_client=qdrant,
            intent_matcher=intent_matcher, anchor_matcher=anchor_matcher,
            collection_name=settings.QDRANT_COLLECTION, registry=registry, db=None, top_k=5,
            relevance_threshold=settings.RELEVANCE_THRESHOLD, hyde_threshold=0.0,
            mmr_lambda=settings.MMR_LAMBDA, rrf_k=settings.RRF_K, reranker=reranker,
            rerank_candidates=settings.RERANK_CANDIDATES, bm25_index=bm25_index,
        )
        if result.chunks:
            question_contexts.append({"query": q["query"], "messages": _build_messages(q["query"], result.chunks)})
    print(f"  Retrieved context for {len(question_contexts)} questions\n")

    # Cloud providers run concurrently; local (ollama) models run one at a time so they do not
    # compete for the same CPU/GPU and distort each other's timings.
    by_provider: dict[str, list[str]] = {}
    for k in model_keys:
        by_provider.setdefault(registry.models[k].provider, []).append(k)

    async def run_group(keys):
        out = []
        for k in keys:
            out.append(await bench_model(k, registry.models[k], question_contexts, registry, args.usage_samples))
        return out

    groups = await asyncio.gather(*(run_group(keys) for keys in by_provider.values()))
    finished = {k: (s, a) for group in groups for k, s, a in group}
    results = {k: finished[k][0] for k in model_keys}
    answers = {k: finished[k][1] for k in model_keys}

    results_dir = os.path.join(root, "bench_results")
    os.makedirs(results_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    with open(os.path.join(results_dir, f"{stamp}.json"), "w") as f:
        json.dump({"models": results, "answers": answers}, f, indent=2)

    header = "| Model | Provider | Success | RL | p50 TTFT | p50 total | tok/s | avg reasoning tok |\n|---|---|---|---|---|---|---|---|\n"
    rows = ""
    for mk, r in results.items():
        rows += (
            f"| {mk} | {r['provider']} | {r['successes']}/{r['questions']} | {r['rate_limited']} | "
            f"{fmt(r['p50_ttft_ms'], ' ms')} | {fmt(r['p50_total_ms'], ' ms')} | {r['avg_tok_per_s']} | "
            f"{fmt(r['avg_reasoning_tokens'])} (n={r['reasoning_samples']}) |\n"
        )
    with open(os.path.join(results_dir, f"{stamp}.md"), "w") as f:
        f.write(f"# Model Benchmark — {stamp}\n\n{header}{rows}\n"
                "RL = questions that hit a rate limit even after one wait-and-retry. tok/s uses an estimate "
                "(characters/4) over the time after the first token.\n\n---\n\n")
        for mk, ans_list in answers.items():
            f.write(f"## {mk}\n\n")
            for a in ans_list:
                f.write(f"**Q:** {a['query']}\n\n")
                f.write(f"**Error:** {a['error']}\n\n" if "error" in a else f"**A:** {a['answer']}\n\n")
            f.write("---\n\n")

    print(f"\n{'=' * 60}\n  Summary\n{'=' * 60}\n")
    print(header + rows)
    print(f"Results: {os.path.join(results_dir, f'{stamp}.json')}")
    print(f"Answers: {os.path.join(results_dir, f'{stamp}.md')}")
    await qdrant.close()


if __name__ == "__main__":
    asyncio.run(main())
