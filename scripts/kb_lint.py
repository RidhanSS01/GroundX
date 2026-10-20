#!/usr/bin/env python3
"""Lint all knowledge base documents for valid frontmatter.

Checks:
  - Every .md file in data/kb/ has YAML frontmatter
  - Required fields: domain, topic, title
  - domain matches the parent directory
  - reviewed is a boolean
  - tags is a list

Usage:
    python scripts/kb_lint.py           # lint all KB docs
    python scripts/kb_lint.py --domain dsa  # lint one domain
"""
import argparse
import os
import re
import sys

import yaml

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
REQUIRED_KEYS = {"domain", "topic", "title"}


def _load_valid_domains() -> set[str]:
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    path = os.path.join(project_root, "config", "domains.yaml")
    try:
        with open(path, "r") as f:
            data = yaml.safe_load(f)
        return set(data.get("domains", {}).keys())
    except Exception:
        return set()


VALID_DOMAINS = _load_valid_domains()
MIN_BODY_WORDS = 50


def lint_file(filepath: str, expected_domain: str | None) -> list[str]:
    errors = []
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()

    match = FRONTMATTER_RE.match(content)
    if not match:
        errors.append("missing YAML frontmatter")
        return errors

    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError as e:
        errors.append(f"invalid YAML: {e}")
        return errors

    if not isinstance(meta, dict):
        errors.append("frontmatter is not a mapping")
        return errors

    missing = REQUIRED_KEYS - meta.keys()
    if missing:
        errors.append(f"missing required keys: {missing}")

    domain_val = meta.get("domain", "")
    if expected_domain and domain_val != expected_domain:
        errors.append(
            f"domain mismatch: expected '{expected_domain}', "
            f"got '{domain_val}'"
        )

    if VALID_DOMAINS and domain_val and domain_val not in VALID_DOMAINS:
        errors.append(f"domain '{domain_val}' not in config/domains.yaml")

    slug = os.path.splitext(os.path.basename(filepath))[0]
    if meta.get("topic") and meta["topic"] != slug:
        errors.append(
            f"topic '{meta['topic']}' doesn't match filename '{slug}'"
        )

    if "reviewed" in meta and not isinstance(meta["reviewed"], bool):
        errors.append(f"reviewed should be bool, got {type(meta['reviewed']).__name__}")

    if "tags" in meta and not isinstance(meta["tags"], list):
        errors.append(f"tags should be a list, got {type(meta['tags']).__name__}")

    body = content[match.end():]
    body_words = len(body.split())
    if body_words < MIN_BODY_WORDS:
        errors.append(f"body too short ({body_words} words, minimum {MIN_BODY_WORDS})")

    headings = re.findall(r"^(#{1,6})\s+(.+)$", body, re.MULTILINE)
    if not headings:
        errors.append("no markdown headings found in body")
    elif headings[0][0] != "#":
        errors.append(f"first heading should be H1, got H{len(headings[0][0])}")

    return errors


def lint_directory(kb_root: str, domain_filter: str | None = None) -> list[tuple[str, list[str]]]:
    results = []
    for root, _dirs, files in os.walk(kb_root):
        for filename in sorted(files):
            if not filename.endswith(".md"):
                continue
            filepath = os.path.join(root, filename)
            rel = os.path.relpath(filepath, kb_root)
            parts = rel.split(os.sep)
            domain = parts[0] if len(parts) > 1 else None

            if domain_filter and domain != domain_filter:
                continue

            errors = lint_file(filepath, expected_domain=domain)
            if errors:
                results.append((rel, errors))
    return results


def main():
    parser = argparse.ArgumentParser(description="Lint KB frontmatter")
    parser.add_argument("--domain", help="Lint only this domain")
    args = parser.parse_args()

    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    kb_root = os.path.join(project_root, "data", "kb")

    results = lint_directory(kb_root, domain_filter=args.domain)
    if not results:
        file_count = sum(
            1 for _, _, files in os.walk(kb_root)
            for f in files if f.endswith(".md")
        )
        print(f"All {file_count} KB documents pass lint checks.")
        return

    for rel, errors in results:
        for err in errors:
            print(f"  FAIL: {rel} — {err}")

    print(f"\n{len(results)} file(s) with errors")
    sys.exit(1)


if __name__ == "__main__":
    main()
