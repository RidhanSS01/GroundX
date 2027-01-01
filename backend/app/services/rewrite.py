"""Standalone-question rewriting for follow-ups.

A follow-up like "And its space complexity?" retrieves nothing useful on its own. When the
conversation already has an exchange AND the question looks dependent, a small fast model turns it
into a standalone question; retrieval, the cache and the log then use that. Standalone questions
skip the LLM call entirely, and a failed or invalid rewrite falls back to the original question:
a rewrite must never block or fail an answer.
"""
import asyncio
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

REWRITE_TIMEOUT_S = 8.0

REWRITE_SYSTEM = (
    "You rewrite a follow-up question into one standalone question for a study assistant's search.\n"
    "Rule: replace references (it, that, one, the second one, 'how about X') with what they refer to in the "
    "conversation, and nothing more. Do NOT add comparisons, extra entities, constraints, definitions or details "
    "that the user did not say. If the user switches to a new topic, ask about the new topic only; do not mention "
    "the old one. Keep the same kind of question the user asked (what, how, why, when).\n"
    "Reply with the standalone question only: one line, no answer, no explanation, no quotes.\n\n"
    "Example 1 (switch of topic: ask about the new topic only)\n"
    "Conversation so far:\nQ1: What is the time complexity of quicksort?\nA1: O(n log n) on average, O(n^2) in the worst case.\n"
    "Follow-up question: How about merge sort?\n"
    "Standalone question: What is the time complexity of merge sort?\n\n"
    "Example 2 (pronoun)\n"
    "Conversation so far:\nQ1: What is a Bloom filter?\nA1: A compact probabilistic set that can say 'maybe present' or 'definitely absent'.\n"
    "Follow-up question: Can it give false negatives?\n"
    "Standalone question: Can a Bloom filter give false negatives?"
)


@dataclass(frozen=True)
class RewriteConfig:
    reference_words: frozenset
    openers: tuple
    short_question_max_words: int
    history_exchanges: int
    history_answer_chars: int
    max_rewrite_chars: int
    answer_history_exchanges: int
    answer_history_chars: int


def load_rewrite_config(path: str | Path) -> RewriteConfig:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return RewriteConfig(
        reference_words=frozenset(w.lower() for w in raw["reference_words"]),
        openers=tuple(o.lower() for o in raw["openers"]),
        short_question_max_words=int(raw["short_question_max_words"]),
        history_exchanges=int(raw["history_exchanges"]),
        history_answer_chars=int(raw["history_answer_chars"]),
        max_rewrite_chars=int(raw["max_rewrite_chars"]),
        answer_history_exchanges=int(raw["answer_history_exchanges"]),
        answer_history_chars=int(raw["answer_history_chars"]),
    )


_WORD = re.compile(r"[a-z0-9']+")


def decide(question: str, has_history: bool, cfg: RewriteConfig) -> tuple[bool, str]:
    """(should_rewrite, reason). Reasons double as `rewrite_skipped_reason` when False."""
    if not has_history:
        return False, "no_history"
    lowered = question.strip().lower()
    words = _WORD.findall(lowered)
    for word in words:
        if word in cfg.reference_words:
            return True, f"reference_word:{word}"
    for opener in cfg.openers:
        if re.match(rf"^{re.escape(opener)}\b", lowered):
            return True, f"opener:{opener}"
    if len(lowered.split()) <= cfg.short_question_max_words:
        return True, "short"
    return False, "standalone"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def clean_and_validate(raw: str | None, original: str, earlier_answers: list[str], cfg: RewriteConfig) -> tuple[str | None, str | None]:
    """(rewrite, None) when usable, else (None, failure_reason)."""
    if raw is None:
        return None, "empty"
    text = raw.strip()
    text = re.sub(r"^(standalone question|rewritten question|question)\s*:\s*", "", text, flags=re.I).strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'`":
        text = text[1:-1].strip()
    if not text:
        return None, "empty"
    if "\n" in text or "\r" in text:
        return None, "multiline"
    if len(text) > cfg.max_rewrite_chars:
        return None, "too_long"
    normalized = _norm(text)
    for answer in earlier_answers:
        if normalized == _norm(answer) or normalized == _norm(answer[: cfg.history_answer_chars]):
            return None, "echoes_answer"
    return text, None


def format_history_for_rewrite(exchanges: list[tuple[str, str]], cfg: RewriteConfig) -> str:
    lines = []
    for i, (q, a) in enumerate(exchanges[-cfg.history_exchanges:], 1):
        snippet = re.sub(r"\s+", " ", a).strip()[: cfg.history_answer_chars]
        lines.append(f"Q{i}: {q}\nA{i}: {snippet}")
    return "\n".join(lines)


def build_rewrite_messages(question: str, exchanges: list[tuple[str, str]], cfg: RewriteConfig) -> list[dict]:
    history = format_history_for_rewrite(exchanges, cfg)
    return [
        {"role": "system", "content": REWRITE_SYSTEM},
        {"role": "user", "content": f"Conversation so far:\n{history}\n\nFollow-up question: {question}\n\nStandalone question:"},
    ]


def format_history_for_answer(exchanges: list[tuple[str, str]], cfg: RewriteConfig) -> str:
    parts = []
    for q, a in exchanges[-cfg.answer_history_exchanges:]:
        snippet = re.sub(r"\s+", " ", a).strip()[: cfg.answer_history_chars]
        parts.append(f"User: {q}\nAssistant: {snippet}")
    return "\n".join(parts)


@dataclass
class RewriteOutcome:
    query: str                      # what retrieval, the cache and the log should use
    original: str
    rewritten: bool = False         # query differs from the original
    llm_called: bool = False        # a model answered (charged), whether or not the result was usable
    skipped_reason: str | None = None
    model: str | None = None


async def rewrite_question(
    question: str,
    exchanges: list[tuple[str, str]],
    cfg: RewriteConfig,
    *,
    complete,
) -> RewriteOutcome:
    """`complete(messages) -> str` runs the gateway `rewrite` route; injected so this stays testable."""
    should, reason = decide(question, bool(exchanges), cfg)
    if not should:
        return RewriteOutcome(query=question, original=question, skipped_reason=reason)

    outcome = RewriteOutcome(query=question, original=question, skipped_reason=None)
    try:
        raw, model = await asyncio.wait_for(
            complete(build_rewrite_messages(question, exchanges, cfg)), timeout=REWRITE_TIMEOUT_S,
        )
    except asyncio.TimeoutError:
        logger.warning("Query rewrite timed out after %.0fs; using the original question", REWRITE_TIMEOUT_S)
        outcome.skipped_reason = "failed:timeout"
        return outcome
    except Exception as exc:
        logger.warning("Query rewrite failed (%s); using the original question", type(exc).__name__)
        outcome.skipped_reason = "failed:error"
        return outcome

    outcome.llm_called = True
    outcome.model = model
    rewrite, failure = clean_and_validate(raw, question, [a for _, a in exchanges], cfg)
    if failure:
        logger.warning("Query rewrite rejected (%s); using the original question", failure)
        outcome.skipped_reason = f"failed:{failure}"
        return outcome

    outcome.query = rewrite
    outcome.rewritten = _norm(rewrite) != _norm(question)
    return outcome
