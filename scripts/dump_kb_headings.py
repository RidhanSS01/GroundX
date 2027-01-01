#!/usr/bin/env python3
"""Write frontend/src/test/kb_headings.json: for every KB document, the heading slugs the API returns.

The frontend test renders each document and checks the page's heading ids equal these slugs, so
the table of contents (built from the API) always links to a real heading. Run this after editing
KB documents; `pytest tests/test_kb_headings_snapshot.py` fails when the file is stale.

Usage:
    python scripts/dump_kb_headings.py
"""
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from app.services.kb_library import KBLibrary  # noqa: E402

OUTPUT = os.path.join(ROOT, "frontend", "src", "test", "kb_headings.json")


def current_snapshot(kb_root: str = os.path.join(ROOT, "data", "kb")) -> dict:
    library = KBLibrary(kb_root)
    out = {}
    for doc in sorted(library.docs(), key=lambda d: (d.domain, d.topic)):
        detail = library.detail(doc.domain, doc.topic)
        out[f"{doc.domain}/{doc.topic}"] = [h["slug"] for h in detail["headings"]]
    return out


if __name__ == "__main__":
    snapshot = current_snapshot()
    with open(OUTPUT, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=0, sort_keys=True)
        f.write("\n")
    print(f"Wrote {OUTPUT}: {len(snapshot)} documents, {sum(len(v) for v in snapshot.values())} headings")
