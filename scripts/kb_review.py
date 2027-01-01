#!/usr/bin/env python3
"""List knowledge base documents by review status.

Usage:
    python scripts/kb_review.py                 # show unreviewed
    python scripts/kb_review.py --all           # show all docs
    python scripts/kb_review.py --domain caching  # filter by domain
"""
import argparse
import os
import re
import sys

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from app.services.kb_review import ReviewError, set_reviewed  # noqa: E402

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


def scan_docs(kb_root: str, domain_filter: str | None = None, show_all: bool = False):
    docs = []
    for root, _dirs, files in os.walk(kb_root):
        for filename in sorted(files):
            if not filename.endswith(".md"):
                continue
            filepath = os.path.join(root, filename)
            rel = os.path.relpath(filepath, kb_root)
            parts = rel.split(os.sep)
            domain = parts[0] if len(parts) > 1 else "unknown"

            if domain_filter and domain != domain_filter:
                continue

            with open(filepath, "r") as f:
                content = f.read()

            match = FRONTMATTER_RE.match(content)
            if not match:
                docs.append({"file": rel, "domain": domain, "reviewed": None, "title": "?"})
                continue

            try:
                meta = yaml.safe_load(match.group(1))
            except yaml.YAMLError:
                docs.append({"file": rel, "domain": domain, "reviewed": None, "title": "?"})
                continue

            reviewed = meta.get("reviewed", False)
            if not show_all and reviewed:
                continue

            docs.append({
                "file": rel,
                "domain": meta.get("domain", domain),
                "reviewed": reviewed,
                "title": meta.get("title", ""),
                "last_reviewed": meta.get("last_reviewed"),
            })

    return docs


def mark_reviewed(kb_root: str, file_path: str, reviewed: bool = True) -> bool:
    full_path = os.path.join(kb_root, file_path)
    try:
        changed = set_reviewed(full_path, reviewed)
    except ReviewError as exc:
        print(f"{file_path}: {exc}")
        return False
    verb = "Marked reviewed" if reviewed else "Marked unreviewed"
    print(f"{verb if changed else 'Already ' + ('reviewed' if reviewed else 'unreviewed')}: {file_path}")
    print("Run scripts/ingest.py to update the search index (the flag is part of each chunk's payload).")
    return True


def print_stats(kb_root: str):
    docs = scan_docs(kb_root, show_all=True)
    from collections import Counter
    by_domain = Counter()
    reviewed_by_domain = Counter()
    for d in docs:
        domain = d["domain"]
        by_domain[domain] += 1
        if d.get("reviewed"):
            reviewed_by_domain[domain] += 1

    total = len(docs)
    total_reviewed = sum(1 for d in docs if d.get("reviewed"))

    print(f"{'Domain':<12} {'Reviewed':>8} {'Total':>6} {'%':>6}")
    print("-" * 36)
    for domain in sorted(by_domain):
        r = reviewed_by_domain[domain]
        t = by_domain[domain]
        pct = (r / t * 100) if t else 0
        print(f"{domain:<12} {r:>8} {t:>6} {pct:>5.0f}%")
    print("-" * 36)
    pct = (total_reviewed / total * 100) if total else 0
    print(f"{'Total':<12} {total_reviewed:>8} {total:>6} {pct:>5.0f}%")


def main():
    parser = argparse.ArgumentParser(description="KB review status")
    parser.add_argument("--domain", help="Filter by domain")
    parser.add_argument("--all", action="store_true", help="Show all docs, not just unreviewed")
    parser.add_argument("--stats", action="store_true", help="Show review statistics")
    parser.add_argument("--mark", metavar="FILE", help="Mark a file as reviewed")
    parser.add_argument("--unmark", metavar="FILE", help="Mark a file as unreviewed")
    args = parser.parse_args()

    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    kb_root = os.path.join(project_root, "data", "kb")

    if args.stats:
        print_stats(kb_root)
        return

    if args.mark:
        mark_reviewed(kb_root, args.mark, reviewed=True)
        return

    if args.unmark:
        mark_reviewed(kb_root, args.unmark, reviewed=False)
        return

    docs = scan_docs(kb_root, domain_filter=args.domain, show_all=args.all)

    if not docs:
        print("No documents found matching criteria.")
        return

    print(f"{'Status':<10} {'Domain':<12} {'File'}")
    print("-" * 70)
    for d in docs:
        status = "OK" if d["reviewed"] else "UNREVIEWED" if d["reviewed"] is False else "NO META"
        print(f"{status:<10} {d['domain']:<12} {d['file']}")

    unreviewed = sum(1 for d in docs if not d.get("reviewed"))
    total = len(docs)
    print(f"\n{unreviewed}/{total} documents need review")


if __name__ == "__main__":
    main()
