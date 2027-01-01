"""Numbers for the public landing page. Everything here is read from real artifacts:

- retrieval quality from the newest full eval run saved in EVAL_RESULTS_DIR, and
- document counts from the knowledge-base files.

Nothing is typed in by hand. A failure to read either simply raises, and the endpoint answers
with an error so the page hides its stats strip rather than showing stale or invented numbers.
"""
import json
import os
from datetime import datetime

REQUIRED_METRICS = ("hit_at_5", "false_positive_count", "hard_negative_total", "ood_refused", "ood_total")


def _load(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def latest_eval(results_dir: str) -> dict | None:
    """The newest run that reports the retrieval metrics and covers the full question set.

    A run limited to some domains (it has fewer questions than the largest run) is skipped: its
    numbers describe a slice, not the system. Runs are ordered by their own timestamp field, then
    by file name."""
    candidates = []
    try:
        names = sorted(n for n in os.listdir(results_dir) if n.endswith(".json"))
    except OSError:
        return None
    for name in names:
        data = _load(os.path.join(results_dir, name))
        if not data:
            continue
        metrics = data.get("metrics")
        per_query = data.get("per_query")
        if not isinstance(metrics, dict) or not isinstance(per_query, list):
            continue
        if any(metrics.get(k) is None for k in REQUIRED_METRICS):
            continue
        if (data.get("config") or {}).get("domains_filter"):
            continue
        candidates.append((data.get("timestamp") or "", name, data, len(per_query)))
    if not candidates:
        return None
    full = max(c[3] for c in candidates)
    timestamp, name, data, n = max((c for c in candidates if c[3] == full), key=lambda c: (c[0], c[1]))
    m = data["metrics"]
    try:
        date = datetime.fromisoformat(timestamp).date().isoformat() if timestamp else name[:10]
    except ValueError:
        date = name[:10]
    dist = m.get("layer_distribution") or {}
    routed = sum(int(dist.get(k, 0)) for k in ("intent", "anchor", "full_search"))
    fast = int(dist.get("intent", 0)) + int(dist.get("anchor", 0))
    return {
        "label": data.get("label") or name.removesuffix(".json"),
        "date": date,
        "question_count": n,
        "hit_at_5": m["hit_at_5"],
        "hard_negative_false_positives": {"count": m["false_positive_count"], "total": m["hard_negative_total"]},
        "ood_refusal": {"refused": m["ood_refused"], "total": m["ood_total"]},
        "mrr": m.get("mrr"),
        # Questions the fast paths (intent + anchor) answered without a model call, out of those routed.
        "fast_path": {"count": fast, "of": routed} if routed else None,
    }


def build_public_stats(results_dir: str, library, domains_cfg: dict) -> dict:
    by_domain = library.stats_by_domain()
    domains = []
    for domain_id, cfg in domains_cfg.items():
        if not cfg.get("enabled", False):
            continue
        counts = by_domain.get(domain_id, {"doc_count": 0, "reviewed_count": 0})
        domains.append({
            "id": domain_id, "display_name": cfg.get("display_name", domain_id),
            "description": cfg.get("description", ""), "doc_count": counts["doc_count"],
        })
    return {
        "eval": latest_eval(results_dir),
        "domains": domains,
        "document_count": sum(d["doc_count"] for d in domains),
    }
