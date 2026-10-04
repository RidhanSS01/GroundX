import re
from dataclasses import dataclass

CODE_PATTERNS = re.compile(
    r"\b(implement|write code|code for|function that|algorithm for|program to)\b",
    re.IGNORECASE,
)
COMPARISON_PATTERNS = re.compile(
    r"\b(compare|vs\.?|versus|difference between|tradeoff|trade-off|"
    r"pros and cons|which is better|advantages|disadvantages)\b",
    re.IGNORECASE,
)
COMPLEX_PATTERNS = re.compile(
    r"\b(explain why|how does|analyze|design|what happens when|edge case|"
    r"prove that|derive|optimize)\b",
    re.IGNORECASE,
)
SIMPLE_PATTERNS = re.compile(
    r"\b(what is|define|time complexity of|space complexity of|"
    r"what are|list the|name the)\b",
    re.IGNORECASE,
)


@dataclass
class Classification:
    query_type: str
    matched_rule: str
    confidence: str


def classify_query(query: str) -> Classification:
    if CODE_PATTERNS.search(query):
        return Classification(
            query_type="code_generation",
            matched_rule="code keyword match",
            confidence="high",
        )

    if COMPARISON_PATTERNS.search(query):
        return Classification(
            query_type="comparison",
            matched_rule="comparison keyword match",
            confidence="high",
        )

    if COMPLEX_PATTERNS.search(query):
        return Classification(
            query_type="complex_reasoning",
            matched_rule="complex keyword match",
            confidence="high",
        )

    if len(query) > 100 or query.count("?") > 1:
        return Classification(
            query_type="complex_reasoning",
            matched_rule="long query or multiple questions",
            confidence="medium",
        )

    if SIMPLE_PATTERNS.search(query) and len(query) < 80:
        return Classification(
            query_type="simple_factual",
            matched_rule="simple keyword match + short query",
            confidence="high",
        )

    return Classification(
        query_type="default",
        matched_rule="no pattern matched",
        confidence="low",
    )
