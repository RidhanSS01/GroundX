#!/usr/bin/env python3
"""Explain why queries expected at Layer 2 (anchor) were not served by it.

For each miss prints the top-2 anchors (question, domain, similarity), the gap,
and which rule blocked the match. Classes:
  (a) below threshold          top-1 similarity < ANCHOR_THRESHOLD
  (b) blocked by ambiguity     similarity ok, query has an ambiguous term
  (c) blocked by close-score   similarity ok, top-2 from different domains within gap
  (d) wrong expectation        needs a human call; this script only flags
                               candidates (top-1 anchor topic differs from the
                               query's expected source topic)

Anchor payloads may lack `domain`; it is then derived from the anchor topic via
KB frontmatter so rule (c) can be evaluated either way.

Usage:
    python scripts/diagnose_anchor_misses.py [eval_result.json]   # default: newest 6a2-* run
"""
import asyncio
import glob
import json
import os
import re
import sys

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.api.kb import load_ambiguity_config, query_has_ambiguous_term
from app.core.config import get_settings
from app.services.anchor_matcher import CLOSE_SCORE_GAP
from app.services.embeddings import EmbeddingService

from qdrant_client import AsyncQdrantClient

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _topic_domains():
    out = {}
    for f in glob.glob(os.path.join(ROOT, "data", "kb", "**", "*.md"), recursive=True):
        m = re.match(r"^---\s*\n(.*?)\n---", open(f, encoding="utf-8").read(), re.S)
        fm = yaml.safe_load(m.group(1))
        out[fm["topic"]] = fm["domain"]
    return out


async def main():
    path = sys.argv[1] if len(sys.argv) > 1 else sorted(glob.glob(os.path.join(ROOT, "eval_results", "*6a2-*.json")))[-1]
    run = json.load(open(path))
    print(f"Run: {run['label']} ({os.path.basename(path)})\n")

    s = get_settings()
    emb = EmbeddingService(s.EMBEDDING_MODEL, query_prefix=s.EMBEDDING_QUERY_PREFIX)
    qd = AsyncQdrantClient(host=s.QDRANT_HOST, port=s.QDRANT_PORT)
    amb = load_ambiguity_config()
    topic_dom = _topic_domains()
    eval_q = {q["query"]: q for q in yaml.safe_load(open(os.path.join(ROOT, "data", "eval_queries.yaml")))["eval_queries"]}

    p45 = json.load(open(os.path.join(ROOT, "eval_results", "2026-10-16_2109_calibrated.json")))
    p45_miss = {r["query"] for r in p45["per_query"] if "expected_layer" in r and not r["layer_correct"]}

    misses = [
        r for r in run["per_query"]
        if r.get("expected_layer") == "anchor" and r.get("actual_layer") != "anchor"
    ]
    print(f"{len(misses)} queries expected at anchor but served elsewhere "
          f"(threshold {s.ANCHOR_THRESHOLD}, close-score gap {CLOSE_SCORE_GAP})\n")

    rows = []
    for i, r in enumerate(misses, 1):
        q = r["query"]
        hits = await qd.query_points(
            collection_name=s.ANCHOR_COLLECTION, query=emb.embed_query(q),
            limit=2, with_payload=True)
        p1, p2 = hits.points[0], hits.points[1]
        d1 = p1.payload.get("domain") or topic_dom.get(p1.payload.get("topic"), "?")
        d2 = p2.payload.get("domain") or topic_dom.get(p2.payload.get("topic"), "?")
        gap = p1.score - p2.score
        below = p1.score < s.ANCHOR_THRESHOLD
        ambiguous = query_has_ambiguous_term(q, amb)
        close = d1 != d2 and gap < CLOSE_SCORE_GAP
        exp_sources = eval_q[q].get("expected_sources", [])
        exp_topics = {os.path.splitext(os.path.basename(x))[0] for x in exp_sources}
        topic_match = p1.payload.get("topic") in exp_topics

        if below:
            cls = "a"
        elif ambiguous:
            cls = "b"
        elif close:
            cls = "c"
        else:
            cls = "?"
        maybe_d = below and not topic_match
        rows.append((cls, maybe_d, p1.score))

        print(f"[{i:2d}] class={cls}{' d?' if maybe_d else ''}{' pre-6A-miss' if q in p45_miss else ''}  {q}")
        print(f"      expected source: {sorted(exp_sources)}")
        print(f"      top1 {p1.score:.4f} [{d1}/{p1.payload.get('topic')}] {p1.payload.get('question')}")
        print(f"      top2 {p2.score:.4f} [{d2}/{p2.payload.get('topic')}] {p2.payload.get('question')}  (gap {gap:.4f})")
        print(f"      below_threshold={below} ambiguous={ambiguous} close_score_if_domains_set={close}\n")

    sims = sorted(x[2] for x in rows)
    print("Summary")
    for c, label in (("a", "below threshold"), ("b", "ambiguity rule"), ("c", "close-score rule"), ("?", "unexplained")):
        print(f"  ({c}) {label:18s} {sum(1 for x in rows if x[0] == c)}")
    print(f"  d? candidates (below threshold AND top-1 anchor topic != expected doc): {sum(1 for x in rows if x[1])}")
    print(f"  top-1 similarity of misses: min={sims[0]:.4f} median={sims[len(sims)//2]:.4f} max={sims[-1]:.4f}")
    print(f"  pre-6A misses (already missing in Phase 4.5): {sum(1 for r in misses if r['query'] in p45_miss)}/{len(misses)}")
    await qd.close()


if __name__ == "__main__":
    asyncio.run(main())
