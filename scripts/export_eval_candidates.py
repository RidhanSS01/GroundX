#!/usr/bin/env python3
"""Export eval-query candidates from the query log.

Exports queries that were thumbs-down, refused, or low-confidence (top rerank score < 0.35),
each tagged with why in `candidate.reasons`, in eval-query format with `expected_sources: []`.
A human fills in expected_sources and moves the entry into data/eval_queries.yaml; this script
never writes there.

Usage:
    cd backend && PYTHONPATH=. python ../scripts/export_eval_candidates.py [--output eval_candidates.yaml]
"""
import argparse
import asyncio
import os
import sys

import motor.motor_asyncio
import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings
from app.services.eval_export import LOW_CONFIDENCE_SCORE, build_eval_candidates, export_filter

PROTECTED = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data", "eval_queries.yaml"))


async def main():
    parser = argparse.ArgumentParser(description="Export eval candidates from the query log")
    parser.add_argument("--output", default="eval_candidates.yaml")
    parser.add_argument("--low-confidence", type=float, default=LOW_CONFIDENCE_SCORE)
    args = parser.parse_args()

    if os.path.abspath(args.output) == PROTECTED:
        print("Refusing to write to data/eval_queries.yaml; review candidates by hand.")
        sys.exit(2)

    settings = get_settings()
    client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGODB_URI)
    db = client[settings.MONGODB_DB_NAME]
    docs = await db.query_log.find(export_filter(args.low_confidence), {"_id": 0}).sort("created_at", -1).to_list(length=1000)
    client.close()

    candidates = build_eval_candidates(docs, args.low_confidence)
    if not candidates:
        print("No matching queries found.")
        return

    with open(args.output, "w", encoding="utf-8") as f:
        yaml.dump({"eval_queries": candidates}, f, default_flow_style=False, allow_unicode=True, sort_keys=False)

    counts: dict[str, int] = {}
    for c in candidates:
        for r in c["candidate"]["reasons"]:
            key = r.split(":")[0]
            counts[key] = counts.get(key, 0) + 1
    print(f"Exported {len(candidates)} candidates to {args.output} ({counts})")


if __name__ == "__main__":
    asyncio.run(main())
