#!/usr/bin/env python3
"""Compare two eval result files side by side.

Usage:
    python scripts/compare_evals.py eval_results/run_a.json eval_results/run_b.json
"""
import json
import sys


def fmt(val, is_pct=False):
    if val is None:
        return "—"
    if is_pct:
        return f"{val:.4f}"
    if isinstance(val, float):
        return f"{val:.4f}"
    return str(val)


def diff_str(a, b, higher_is_better=True):
    if a is None or b is None:
        return ""
    delta = b - a
    if delta == 0:
        return "  (=)"
    arrow = "↑" if delta > 0 else "↓"
    good = (delta > 0) == higher_is_better
    sign = "+" if delta > 0 else ""
    if isinstance(a, float):
        return f"  {arrow} {sign}{delta:.4f} {'✓' if good else '✗'}"
    return f"  {arrow} {sign}{delta} {'✓' if good else '✗'}"


def main():
    if len(sys.argv) != 3:
        print("Usage: compare_evals.py <file_a.json> <file_b.json>")
        sys.exit(1)

    with open(sys.argv[1]) as f:
        a = json.load(f)
    with open(sys.argv[2]) as f:
        b = json.load(f)

    ma = a["metrics"]
    mb = b["metrics"]

    print(f"\n{'=' * 70}")
    print(f"  Eval Comparison")
    print(f"{'=' * 70}")
    print(f"  A: {a['label']} ({a['timestamp'][:16]})")
    print(f"  B: {b['label']} ({b['timestamp'][:16]})")
    print()

    # Config diff
    ca = a.get("config", {})
    cb = b.get("config", {})
    config_diffs = []
    all_keys = sorted(set(list(ca.keys()) + list(cb.keys())))
    for k in all_keys:
        va = ca.get(k)
        vb = cb.get(k)
        if va != vb:
            config_diffs.append((k, va, vb))
    if config_diffs:
        print("  Config changes:")
        for k, va, vb in config_diffs:
            print(f"    {k}: {va} → {vb}")
        print()

    # Metrics comparison
    rows = [
        ("Routing accuracy", "routing_accuracy", True, True),
        ("Hit@5", "hit_at_5", True, True),
        ("MRR", "mrr", True, True),
        ("Source precision@5", "source_precision_at_5", True, True),
        ("Recall@5", "recall_at_5", True, True),
        ("nDCG@5", "ndcg_at_5", True, True),
        ("L1/L2 false-positive rate", "false_positive_rate", True, False),
        ("OOD refusal rate", "ood_refusal_rate", True, True),
        ("HyDE trigger count", "hyde_trigger_count", False, None),
    ]

    header = f"  {'Metric':<30s} {'A':>10s} {'B':>10s}  {'Delta'}"
    print(header)
    print(f"  {'-' * 65}")

    for label, key, is_pct, higher_better in rows:
        va = ma.get(key)
        vb = mb.get(key)
        d = diff_str(va, vb, higher_better) if higher_better is not None else ""
        print(f"  {label:<30s} {fmt(va, is_pct):>10s} {fmt(vb, is_pct):>10s}{d}")

    for group in ("single_source", "multi_source"):
        ga = ma.get("by_source_count", {}).get(group, {})
        gb = mb.get("by_source_count", {}).get(group, {})
        if not (ga or gb):
            continue
        for label, key in (("Hit@5", "hit_at_5"), ("Recall@5", "recall_at_5"), ("nDCG@5", "ndcg_at_5")):
            va, vb = ga.get(key), gb.get(key)
            print(f"  {group + ' ' + label:<30s} {fmt(va):>10s} {fmt(vb):>10s}{diff_str(va, vb)}")

    # Layer distribution
    print(f"\n  Layer distribution:")
    for layer in ["intent", "anchor", "full_search"]:
        va = ma.get("layer_distribution", {}).get(layer, 0)
        vb = mb.get("layer_distribution", {}).get(layer, 0)
        delta = vb - va
        sign = "+" if delta > 0 else ""
        d = f"  ({sign}{delta})" if delta != 0 else ""
        print(f"    {layer:14s}  {va:>4d}  →  {vb:>4d}{d}")

    # Latency
    print(f"\n  Latency p50 (ms):")
    for layer in ["intent", "anchor", "full_search"]:
        la = ma.get("latency_ms", {}).get(layer, {})
        lb = mb.get("latency_ms", {}).get(layer, {})
        pa = la.get("p50", "—")
        pb = lb.get("p50", "—")
        print(f"    {layer:14s}  {str(pa):>6s}  →  {str(pb):>6s}")

    print()


if __name__ == "__main__":
    main()
