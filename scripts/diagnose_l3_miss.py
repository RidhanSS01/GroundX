#!/usr/bin/env python3
"""Explain a Layer-3 miss: what was retrieved, where the expected source ranked,
and whether the expected docs contain the answer text at all.

Usage:
    python scripts/diagnose_l3_miss.py "how does BFS work on a weighted graph" \
        --expect dsa/data-structures/graphs-traversal.md \
        --expect dsa/algorithms/graph-shortest-path.md \
        --grep weighted --grep dijkstra
"""
import argparse
import asyncio
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings
from app.services.bm25_index import BM25Index
from app.services.embeddings import EmbeddingService
from app.services.hybrid_search import reciprocal_rank_fusion, semantic_search
from app.services.reranker import Reranker
from app.services.retrieval_pipeline import retrieval_pipeline

from qdrant_client import AsyncQdrantClient

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class _NoIntent:
    def match(self, *a, **k):
        return None


class _NoAnchor:
    async def match(self, *a, **k):
        return None


def _heading(text: str) -> str:
    m = re.match(r"^\[(.+?)\]", text.strip())
    if m:
        return m.group(1)
    m = re.search(r"^\[(.+?)\]\s*$", text, re.M)
    return m.group(1) if m else "(no heading path)"


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("--expect", action="append", default=[])
    ap.add_argument("--grep", action="append", default=[], help="terms to look for in expected docs")
    args = ap.parse_args()

    s = get_settings()
    emb = EmbeddingService(s.EMBEDDING_MODEL, query_prefix=s.EMBEDDING_QUERY_PREFIX)
    qd = AsyncQdrantClient(host=s.QDRANT_HOST, port=s.QDRANT_PORT)
    rr = Reranker(s.RERANKER_MODEL)
    bm25 = BM25Index()
    await bm25.build(qd, s.QDRANT_COLLECTION)

    print(f"\nQUERY: {args.query}\nEXPECTED: {args.expect}\n")

    qv = emb.embed_query(args.query)
    sem = await semantic_search(qv, qd, s.QDRANT_COLLECTION, top_k=s.RERANK_CANDIDATES)
    kw = bm25.search(args.query, top_k=s.RERANK_CANDIDATES)
    fused = reciprocal_rank_fusion(sem, kw, k=s.RRF_K, top_n=s.RERANK_CANDIDATES)
    sem_rank = {c.chunk_id: i for i, c in enumerate(sem, 1)}
    kw_rank = {c.chunk_id: i for i, c in enumerate(kw, 1)}
    scored = await rr.rerank(args.query, fused)
    cand_ids = {c.chunk_id for c, _ in scored}

    print(f"Candidate pool: semantic {len(sem)}, bm25 {len(kw)}, fused {len(fused)} -> reranked")
    exp_in_sem = [c for c in sem if c.source_file in args.expect]
    exp_in_kw = [c for c in kw if c.source_file in args.expect]
    print(f"  expected-source chunks in semantic top-{len(sem)}: {len(exp_in_sem)}, in bm25 top-{len(kw)}: {len(exp_in_kw)}")

    print("\nReranked candidates (rank, score, domain, file, heading, sem_rank, bm25_rank):")
    for i, (c, sc) in enumerate(scored, 1):
        star = "  <== EXPECTED" if c.source_file in args.expect else ""
        if i <= 8 or star:
            print(f"  {i:2d}  {sc:.4f}  {c.domain:9s} {c.source_file}  [{_heading(c.text)[:60]}]  "
                  f"sem={sem_rank.get(c.chunk_id, '-')} bm25={kw_rank.get(c.chunk_id, '-')}{star}")

    res = await retrieval_pipeline(
        query=args.query, embedding_service=emb, qdrant_client=qd,
        intent_matcher=_NoIntent(), anchor_matcher=_NoAnchor(),
        collection_name=s.QDRANT_COLLECTION, registry=None, db=None, top_k=5,
        relevance_threshold=-1.0, hyde_threshold=-1.0, mmr_lambda=s.MMR_LAMBDA,
        rrf_k=s.RRF_K, reranker=rr, rerank_candidates=s.RERANK_CANDIDATES, bm25_index=bm25,
    )
    print("\nFinal top-5 after MMR (domain, file, heading, rerank score):")
    for i, c in enumerate(res.chunks, 1):
        star = "  <== EXPECTED" if c.source_file in args.expect else ""
        print(f"  {i}  {c.similarity_score:.4f}  {c.domain:9s} {c.source_file}  [{_heading(c.text)[:70]}]{star}")

    print("\nDo the expected docs contain the content? (case-insensitive matches per term)")
    for src in args.expect:
        path = os.path.join(ROOT, "data", "kb", src)
        text = open(path, encoding="utf-8").read()
        for term in args.grep:
            hits = [m.start() for m in re.finditer(re.escape(term), text, re.I)]
            print(f"  {src}: '{term}' x{len(hits)}")
            for pos in hits[:2]:
                snippet = text[max(0, pos - 90): pos + 130].replace("\n", " ")
                print(f"      ...{snippet}...")
    await qd.close()


if __name__ == "__main__":
    asyncio.run(main())
