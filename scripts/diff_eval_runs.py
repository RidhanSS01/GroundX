#!/usr/bin/env python3
"""Compare two eval runs at the retrieved-chunk level.

Aggregate Hit@5/MRR are file-level and coarse. This shows whether the final
top-5 actually changed between two runs, which tells you whether the eval is
sensitive to the index it read.

Usage:
    python scripts/diff_eval_runs.py eval_results/A.json eval_results/B.json
    python scripts/diff_eval_runs.py A.json B.json --examples 8
"""
import argparse
import json
import os

import yaml

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _load(path):
    with open(path, "r") as f:
        return json.load(f)


def _expected_lookup():
    path = os.path.join(PROJECT_ROOT, "data", "eval_queries.yaml")
    with open(path, "r") as f:
        data = yaml.safe_load(f)
    return {
        q["query"]: q.get("expected_sources", [])
        for q in data.get("eval_queries", [])
    }


def _first_correct_rank(sources, expected):
    for rank, src in enumerate(sources, 1):
        if src in expected:
            return rank
    return None


def _precision(sources, expected):
    if not sources or not expected:
        return 0.0
    return sum(1 for s in sources if s in expected) / len(sources)


def _by_query(run):
    return {r["query"]: r for r in run["per_query"] if "error" not in r}


def _fmt_list(items):
    return "[" + ", ".join(items) + "]" if items else "[]"


def main():
    parser = argparse.ArgumentParser(description="Diff two eval runs per query")
    parser.add_argument("a")
    parser.add_argument("b")
    parser.add_argument("--examples", type=int, default=5)
    args = parser.parse_args()

    run_a, run_b = _load(args.a), _load(args.b)
    expected_yaml = _expected_lookup()
    qa, qb = _by_query(run_a), _by_query(run_b)
    common = [q for q in qa if q in qb]

    print(f"A: {run_a['label']}  ({os.path.basename(args.a)})")
    print(f"B: {run_b['label']}  ({os.path.basename(args.b)})")
    for name, run in (("A", run_a), ("B", run_b)):
        idx = run.get("index")
        if idx:
            print(
                f"  {name} index: {idx['collection']} points={idx['points_count']} "
                f"kb_version={idx['kb_version']} median_tokens={idx['chunk_tokens']['median']} "
                f"content_sha={idx['chunk_content_sha']}"
            )
        else:
            print(f"  {name} index: (not recorded — run predates 6A.2 metadata)")

    has_ids = all(
        "top_chunk_ids" in r
        for r in list(qa.values()) + list(qb.values())
        if r.get("actual_layer") == "full_search" and "expected_layer" in r
    )

    l3 = [
        q for q in common
        if "expected_layer" in qa[q] and "expected_layer" in qb[q]
        and qa[q].get("actual_layer") == "full_search"
        and qb[q].get("actual_layer") == "full_search"
    ]
    layer_changed = [
        q for q in common
        if qa[q].get("actual_layer") != qb[q].get("actual_layer")
    ]

    ids_differ, hashes_differ, sources_differ, source_set_differ, rank_changed = [], [], [], [], []
    prec_a, prec_b = [], []

    for q in l3:
        ra, rb = qa[q], qb[q]
        sa, sb = ra.get("top_sources", []), rb.get("top_sources", [])
        expected = ra.get("expected_sources") or rb.get("expected_sources") or expected_yaml.get(q, [])

        if has_ids and ra["top_chunk_ids"] != rb["top_chunk_ids"]:
            ids_differ.append(q)
        if has_ids and ra.get("top_chunk_hashes") != rb.get("top_chunk_hashes"):
            hashes_differ.append(q)
        if sa != sb:
            sources_differ.append(q)
        if set(sa) != set(sb):
            source_set_differ.append(q)
        if expected:
            if _first_correct_rank(sa, expected) != _first_correct_rank(sb, expected):
                rank_changed.append(q)
            prec_a.append(_precision(sa, expected))
            prec_b.append(_precision(sb, expected))

    print(f"\nQueries in both runs:                         {len(common)}")
    print(f"Layer-3 in both runs:                         {len(l3)}")
    print(f"Routing layer changed:                        {len(layer_changed)}")
    if has_ids:
        print(f"Top-5 chunk IDs differ (file:index):          {len(ids_differ)}/{len(l3)}")
        print(f"Top-5 chunk text differs (content hash):      {len(hashes_differ)}/{len(l3)}")
    else:
        print("Top-5 chunk IDs differ:                       n/a (one run has no chunk IDs)")
    print(f"Top-5 source list differs (ordered, w/ dups): {len(sources_differ)}/{len(l3)}")
    print(f"Top-5 source SET differs:                     {len(source_set_differ)}/{len(l3)}")
    print(f"First-correct-rank changed:                   {len(rank_changed)}/{len(l3)}")
    if prec_a:
        print(
            f"Source precision@5 (from top_sources):        "
            f"A={sum(prec_a)/len(prec_a):.4f}  B={sum(prec_b)/len(prec_b):.4f}  (n={len(prec_a)})"
        )

    if layer_changed:
        print("\nRouting changes:")
        for q in layer_changed[:10]:
            print(f"  {qa[q].get('actual_layer'):12s} -> {qb[q].get('actual_layer'):12s}  {q[:70]}")

    examples = (ids_differ or sources_differ)[: args.examples]
    if examples:
        print(f"\nExamples ({len(examples)}):")
    for q in examples:
        ra, rb = qa[q], qb[q]
        print(f"\n  Q: {q}")
        print(f"    expected: {_fmt_list(ra.get('expected_sources') or expected_yaml.get(q, []))}")
        for name, r in (("A", ra), ("B", rb)):
            print(f"    {name} sources: {_fmt_list(r.get('top_sources', []))}")
            if has_ids:
                print(f"    {name} chunks:  {_fmt_list(r.get('top_chunk_ids', []))}")


if __name__ == "__main__":
    main()
