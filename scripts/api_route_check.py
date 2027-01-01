#!/usr/bin/env python3
"""Check that the HTTP stream endpoint routes queries to the same layer as the eval's direct pipeline.

Picks 5 eval queries per layer (intent, anchor, full_search) whose direct pipeline layer equals
their expected layer, sends each through GET /api/chat/stream the way the UI does (query only, no
`domains` param), and compares the layer in the final SSE event with the direct pipeline result.
Exit code 1 on any mismatch, 2 if the server is unreachable.

A full_search query may come back as layer "cache" (an earlier answer for the same query is cached;
only Layer-3 answers are ever cached). That is reported and accepted for full_search only.

Usage (server running):
    cd backend && PYTHONPATH=. python ../scripts/api_route_check.py [--base-url http://localhost:8000]
"""
import argparse
import asyncio
import json
import os
import sys

import httpx
import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from qdrant_client import AsyncQdrantClient

from app.api.kb import load_ambiguity_config
from app.core.config import get_settings
from app.services.anchor_matcher import AnchorMatcher
from app.services.embeddings import EmbeddingService
from app.services.intent_matcher import IntentMatcher
from app.services.retrieval_pipeline import retrieval_pipeline

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LAYERS = ("intent", "anchor", "full_search")
PER_LAYER = 5


def stream_final_event(client: httpx.Client, base_url: str, query: str) -> dict:
    final = None
    with client.stream("GET", f"{base_url}/api/chat/stream", params={"query": query}) as resp:
        resp.raise_for_status()
        for line in resp.iter_lines():
            if line.startswith("data: "):
                event = json.loads(line[6:])
                if event.get("done"):
                    final = event
    if final is None:
        raise RuntimeError("stream ended without a final event")
    return final


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base-url", default="http://localhost:8000")
    args = parser.parse_args()

    try:
        httpx.get(f"{args.base_url}/health", timeout=5).raise_for_status()
    except Exception as exc:
        print(f"Server not reachable at {args.base_url}: {exc}")
        return 2

    settings = get_settings()
    embedding_service = EmbeddingService(settings.EMBEDDING_MODEL, query_prefix=settings.EMBEDDING_QUERY_PREFIX)
    qdrant = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
    intent_matcher = IntentMatcher(os.path.join(ROOT, settings.INTENTS_CONFIG_PATH))
    anchor_matcher = AnchorMatcher(settings.ANCHOR_COLLECTION, settings.ANCHOR_THRESHOLD)
    ambiguity_config = load_ambiguity_config()

    with open(os.path.join(ROOT, "data", "eval_queries.yaml"), encoding="utf-8") as f:
        queries = yaml.safe_load(f)["eval_queries"]
    candidates = [q for q in queries if q.get("expected") != "refuse" and q.get("expected_layer") in LAYERS]

    async def direct_layer(query: str) -> str:
        result = await retrieval_pipeline(
            query=query,
            embedding_service=embedding_service,
            qdrant_client=qdrant,
            intent_matcher=intent_matcher,
            anchor_matcher=anchor_matcher,
            collection_name=settings.QDRANT_COLLECTION,
            registry=None,
            db=None,
            top_k=5,
            relevance_threshold=settings.RELEVANCE_THRESHOLD,
            hyde_threshold=0.0,
            mmr_lambda=settings.MMR_LAMBDA,
            rrf_k=settings.RRF_K,
            reranker=None,
            bm25_index=None,
            ambiguous_terms=ambiguity_config,
        )
        return result.layer

    picked: dict[str, list[tuple[str, str]]] = {layer: [] for layer in LAYERS}
    for q in candidates:
        layer = q["expected_layer"]
        if len(picked[layer]) >= PER_LAYER:
            continue
        direct = await direct_layer(q["query"])
        if direct == layer:
            picked[layer].append((q["query"], direct))
        if all(len(v) >= PER_LAYER for v in picked.values()):
            break
    await qdrant.close()

    for layer in LAYERS:
        if len(picked[layer]) < PER_LAYER:
            print(f"WARNING: only {len(picked[layer])} eval queries available for {layer}")

    print(f"{'expected':<12}{'direct':<13}{'http':<13}{'result':<8}query")
    mismatches = 0
    sys.path.insert(0, os.path.dirname(__file__))
    from gx_client import MissingAdminCredentials, admin_client

    try:
        client = admin_client(args.base_url, timeout=180)  # admin: unlimited, so 15 queries are not rate limited
    except MissingAdminCredentials as e:
        print(e)
        return 2
    with client:
        for layer in LAYERS:
            for query, direct in picked[layer]:
                final = stream_final_event(client, args.base_url, query)
                http_layer = final["retrieval"]["layer"]
                note = ""
                ok = http_layer == direct
                if not ok and direct == "full_search" and http_layer == "cache":
                    ok, note = True, " (cached L3 answer)"
                if not ok:
                    mismatches += 1
                print(f"{layer:<12}{direct:<13}{http_layer:<13}{'ok' if ok else 'FAIL':<8}{query[:60]}{note}")

    total = sum(len(v) for v in picked.values())
    print(f"\n{total - mismatches}/{total} match")
    return 1 if mismatches or total == 0 else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
