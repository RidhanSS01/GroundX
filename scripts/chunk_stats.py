#!/usr/bin/env python3
"""Print chunk statistics per domain and overall.

Usage:
    python scripts/chunk_stats.py           # stats for current chunker
    python scripts/chunk_stats.py --json    # machine-readable output
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.services.chunker import chunk_document
from app.services.loader import load_documents
from app.core.config import get_settings


def _estimate_tokens(text: str) -> int:
    return max(1, len(text.split()))


def compute_stats(token_counts: list[int]) -> dict:
    if not token_counts:
        return {}
    s = sorted(token_counts)
    n = len(s)
    return {
        "count": n,
        "min": s[0],
        "p10": s[max(0, int(n * 0.10))],
        "median": s[n // 2],
        "p90": s[min(n - 1, int(n * 0.90))],
        "max": s[-1],
        "under_100": sum(1 for t in s if t < 100),
    }


def main():
    parser = argparse.ArgumentParser(description="Chunk size statistics")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args()

    settings = get_settings()
    data_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "data", "kb")
    )

    documents = load_documents(data_dir)
    if not documents:
        print("No documents found.")
        return

    domain_chunks: dict[str, list] = {}
    all_token_counts: list[int] = []
    smallest: list[tuple[int, str, str]] = []

    for doc in documents:
        chunks = chunk_document(
            doc.content,
            doc.metadata,
            chunk_size=settings.CHUNK_SIZE,
            chunk_overlap=settings.CHUNK_OVERLAP,
        )
        domain = doc.metadata.get("domain", "unknown")
        if domain not in domain_chunks:
            domain_chunks[domain] = []

        for c in chunks:
            tokens = _estimate_tokens(c.text)
            domain_chunks[domain].append(tokens)
            all_token_counts.append(tokens)
            heading_path = c.metadata.get("heading_path", "")
            filename = c.metadata.get("filename", "")
            smallest.append((tokens, filename, heading_path))

    smallest.sort(key=lambda x: x[0])

    result = {
        "total_docs": len(documents),
        "total_chunks": len(all_token_counts),
        "overall": compute_stats(all_token_counts),
        "per_domain": {},
        "smallest_10": [
            {"tokens": t, "file": f, "heading_path": h}
            for t, f, h in smallest[:10]
        ],
    }

    for domain in sorted(domain_chunks):
        result["per_domain"][domain] = {
            "docs": len(set(
                doc.metadata["filename"]
                for doc in documents
                if doc.metadata.get("domain") == domain
            )),
            **compute_stats(domain_chunks[domain]),
        }

    if args.json:
        print(json.dumps(result, indent=2))
        return

    print(f"Total: {result['total_docs']} docs, {result['total_chunks']} chunks\n")

    overall = result["overall"]
    print(f"Overall token stats:")
    print(f"  min={overall['min']}  p10={overall['p10']}  median={overall['median']}  p90={overall['p90']}  max={overall['max']}")
    print(f"  chunks under 100 tokens: {overall['under_100']}\n")

    print(f"{'Domain':<12} {'Docs':>5} {'Chunks':>7} {'Min':>5} {'P10':>5} {'Med':>5} {'P90':>5} {'Max':>5} {'<100':>5}")
    print("-" * 72)
    for domain in sorted(result["per_domain"]):
        d = result["per_domain"][domain]
        print(f"{domain:<12} {d['docs']:>5} {d['count']:>7} {d['min']:>5} {d['p10']:>5} {d['median']:>5} {d['p90']:>5} {d['max']:>5} {d['under_100']:>5}")

    print(f"\n10 smallest chunks:")
    for item in result["smallest_10"]:
        print(f"  {item['tokens']:>4} tokens  {item['file']:<45}  {item['heading_path']}")


if __name__ == "__main__":
    main()
