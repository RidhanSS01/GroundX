import re
from dataclasses import dataclass

import yaml

MAX_WORD_COUNT = 12

QUALIFIER_BLOCKLIST = frozenset({
    "linked list", "weighted", "negative weight", "directed graph",
    "undirected graph", "worst case", "best case", "in place",
    "without", "instead of", "on a ", "for a ", "when the", "if the",
    "how do you prevent", "how to prevent", "with duplicate",
    "self-balanc", "fibonacci heap", "three-way", "step by step",
})


def _normalize(query: str) -> str:
    q = query.lower().strip()
    q = q.rstrip("?.!")
    q = re.sub(r"\s+", " ", q).strip()
    return q


def _query_is_ambiguous(normalized: str, ambiguous_terms) -> bool:
    from app.api.kb import AmbiguityConfig
    if isinstance(ambiguous_terms, AmbiguityConfig):
        from app.api.kb import query_has_ambiguous_term
        return query_has_ambiguous_term(normalized, ambiguous_terms)
    for term in ambiguous_terms:
        if re.search(rf"\b{re.escape(term)}\b", normalized):
            return True
    return False


@dataclass
class IntentResult:
    answer: str
    topic: str
    matched_pattern: str
    confidence: float


class IntentMatcher:
    def __init__(self, config_path: str):
        with open(config_path, "r") as f:
            data = yaml.safe_load(f)

        self._patterns: list[tuple[re.Pattern, dict]] = []
        for intent in data.get("intents", []):
            compiled = re.compile(intent["pattern"])
            self._patterns.append((compiled, intent))

    def match(
        self,
        query: str,
        domains: list[str] | None = None,
        ambiguous_terms: set[str] | None = None,
    ) -> IntentResult | None:
        normalized = _normalize(query)

        words = normalized.split()
        if len(words) > MAX_WORD_COUNT:
            return None

        for blocker in QUALIFIER_BLOCKLIST:
            if blocker in normalized:
                return None

        if not domains and ambiguous_terms:
            if _query_is_ambiguous(normalized, ambiguous_terms):
                return None

        for pattern, intent in self._patterns:
            if pattern.fullmatch(normalized):
                return IntentResult(
                    answer=intent["answer"],
                    topic=intent["topic"],
                    matched_pattern=intent["pattern"],
                    confidence=intent.get("confidence", 1.0),
                )
        return None
