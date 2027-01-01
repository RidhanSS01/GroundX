"""Turn query-log rows into eval-query candidates (never written to eval_queries.yaml)."""

LOW_CONFIDENCE_SCORE = 0.35


def export_filter(low_confidence: float = LOW_CONFIDENCE_SCORE) -> dict:
    return {"$or": [
        {"feedback.rating": "down"},
        {"refused": True},
        {"top_rerank_score": {"$lt": low_confidence}},
    ]}


def export_reasons(doc: dict, low_confidence: float = LOW_CONFIDENCE_SCORE) -> list[str]:
    reasons = []
    feedback = doc.get("feedback") or {}
    if feedback.get("rating") == "down":
        reasons.append(f"thumbs_down:{feedback.get('reason') or 'other'}")
    if doc.get("refused"):
        reasons.append("refused")
    score = doc.get("top_rerank_score")
    if score is not None and score < low_confidence:
        reasons.append("low_confidence")
    return reasons


def build_eval_candidates(docs: list[dict], low_confidence: float = LOW_CONFIDENCE_SCORE) -> list[dict]:
    """One candidate per distinct query text (newest log row wins; reasons are merged)."""
    by_query: dict[str, dict] = {}
    for doc in sorted(docs, key=lambda d: d.get("created_at") or 0, reverse=True):
        reasons = export_reasons(doc, low_confidence)
        if not reasons:
            continue
        key = doc["query"].strip().lower()
        if key in by_query:
            merged = by_query[key]["candidate"]["reasons"]
            merged.extend(r for r in reasons if r not in merged)
            continue
        chunks = (doc.get("retrieval") or {}).get("chunks") or []
        feedback = doc.get("feedback") or {}
        entry = {
            "query": doc["query"],
            "expected_layer": doc.get("layer") if doc.get("layer") in ("intent", "anchor", "full_search") else "full_search",
            "expected_sources": [],
            "candidate": {
                "reasons": list(reasons),
                "query_id": doc.get("query_id"),
                "observed_layer": doc.get("layer"),
                "top_rerank_score": doc.get("top_rerank_score"),
                "observed_sources": sorted({c.get("source_file", "") for c in chunks if c.get("source_file")}),
                "domains": doc.get("domains"),
            },
        }
        if feedback.get("note"):
            entry["candidate"]["feedback_note"] = feedback["note"]
        by_query[key] = entry
    return list(by_query.values())
