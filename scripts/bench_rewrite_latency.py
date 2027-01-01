#!/usr/bin/env python3
"""Does a long-lived HTTP client lower provider latency? Interleaved A/B on the real `rewrite` call.

A = a fresh client per call (what every adapter did before Phase 10A: TCP + TLS setup inside each call)
B = the adapter's shared client (keep-alive)

The same model, prompt and parameters are used for both, calls alternate A,B / B,A so network drift
hits both equally, and they are spaced to stay under the free-tier TPM limit. Real network calls.

Usage:
    cd backend && PYTHONPATH=. ../env/bin/python ../scripts/bench_rewrite_latency.py [--calls 20] [--gap 3]
"""
import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from datetime import datetime

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

from app.adapters import init_adapters  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.services.rewrite import build_rewrite_messages, load_rewrite_config  # noqa: E402

MODEL = "qwen/qwen3.8-27b"          # groq-qwen, the first candidate of the rewrite route
HISTORY = [("How does Bellman-Ford handle negative edge weights?",
            "Bellman-Ford relaxes every edge V-1 times, so a negative edge found later can still lower a distance.")]


def pct(values, p):
    s = sorted(values)
    return s[min(len(s) - 1, max(0, round(p * (len(s) - 1))))]


def summarize(values):
    return {"n": len(values), "p50_ms": round(statistics.median(values)), "p95_ms": round(pct(values, 0.95)),
            "mean_ms": round(statistics.mean(values)), "min_ms": round(min(values)), "max_ms": round(max(values))}


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calls", type=int, default=20, help="calls per variant")
    ap.add_argument("--gap", type=float, default=3.0, help="seconds between calls")
    args = ap.parse_args()

    settings = get_settings()
    registry = init_adapters(settings=settings)
    adapter = registry.get_adapter("groq")
    if not registry.is_enabled("groq"):
        sys.exit("groq is disabled (no GROQ_API_KEY)")
    cfg = load_rewrite_config(os.path.join(ROOT, "config", "rewrite.yaml"))
    messages = build_rewrite_messages("And its space complexity?", HISTORY, cfg)
    params = dict(reasoning={"effort": "none"}, max_tokens=80, temperature=0, timeout=8, system_prompt_mode="user")

    async def shared():
        t = time.perf_counter()
        r = await adapter.complete(messages, MODEL, **params)
        return (time.perf_counter() - t) * 1000, r.text

    async def per_call():
        t = time.perf_counter()
        async with httpx.AsyncClient(timeout=adapter._default_timeout) as c:      # the old behaviour
            keep, adapter._client = adapter._client, c
            try:
                r = await adapter.complete(messages, MODEL, **params)
            finally:
                adapter._client = keep
        return (time.perf_counter() - t) * 1000, r.text

    await shared()                      # warm the shared connection and the model; not counted
    a_ms, b_ms, texts = [], [], set()
    for i in range(args.calls):
        order = [("A", per_call), ("B", shared)] if i % 2 == 0 else [("B", shared), ("A", per_call)]
        for label, fn in order:
            ms, text = await fn()
            (a_ms if label == "A" else b_ms).append(ms)
            texts.add(text.strip())
            await asyncio.sleep(args.gap)
    await registry.aclose()

    result = {"model": MODEL, "calls_per_variant": args.calls, "gap_s": args.gap,
              "A_fresh_client_per_call": summarize(a_ms), "B_shared_client": summarize(b_ms),
              "distinct_outputs": len(texts), "raw_A_ms": [round(x) for x in a_ms], "raw_B_ms": [round(x) for x in b_ms]}
    os.makedirs(os.path.join(ROOT, "bench_results"), exist_ok=True)
    out = os.path.join(ROOT, "bench_results", f"{datetime.now():%Y-%m-%d_%H%M}_rewrite_latency.json")
    json.dump(result, open(out, "w"), indent=2)
    print(json.dumps({k: v for k, v in result.items() if not k.startswith("raw")}, indent=2))
    print("saved", out)


if __name__ == "__main__":
    asyncio.run(main())
