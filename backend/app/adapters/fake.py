"""A deterministic stand-in for every LLM provider, for end-to-end tests (LLM_MODE=fake).

No network, no keys, no randomness: the same prompt always yields the same answer. Behaviour is
chosen by a marker in the question, so a test controls it from the question it types:

    (none)           a short grounded-looking answer that cites [1] and [2]
    [[fake:thought]] the model "thinks" inside <thought>…</thought> and cites as 【1†L9-L14】, which the
                     real think filter and citation normalizer must clean up
    [[fake:xss]]     the answer contains HTML and a javascript: link, which must render as plain text
    [[fake:slow]]    a long answer streamed slowly, so a test can press Stop part-way
    [[fake:fail]]    the provider fails with a server error (exercises fallback)

The raw text goes through the same ThinkTagFilter and CitationNormalizer as a real provider's, in
small pieces, so tags and citation marks split across chunks are exercised. Rewrite and HyDE prompts
get a plausible deterministic reply. The registry refuses to build this adapter in prod.
"""
import asyncio
import re
import time
from collections.abc import AsyncGenerator

from app.adapters.base import BaseLLMAdapter, LLMResponse
from app.adapters.citation_normalizer import CitationNormalizer
from app.adapters.errors import ProviderServerError
from app.adapters.think_filter import ThinkTagFilter

FAKE_TAGS = ["think", "thought"]
MARKER = re.compile(r"\[\[fake:(\w+)\]\]")
CHUNK_CHARS = 3
SLOW_WORD_DELAY_S = 0.12


def _last_user(messages: list[dict]) -> str:
    return next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")


def _system(messages: list[dict]) -> str:
    return next((m["content"] for m in messages if m.get("role") == "system"), "")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", MARKER.sub("", text)).strip()


def _question(user: str) -> str:
    m = re.search(r"Question: (.*?)(?:\nThe same question made standalone: (.*))?\s*$", user, re.S)
    return _clean((m.group(2) or m.group(1)) if m else user)


def _rewrite(user: str) -> str:
    """Stand-in for the standalone-question rewrite: names the previous question and keeps the follow-up."""
    questions = re.findall(r"^Q\d+: (.*)$", user, re.M)
    follow = re.search(r"Follow-up question: (.*?)\n", user)
    previous = _clean(questions[-1]).rstrip("?") if questions else ""
    return f"About \"{previous}\": {_clean(follow.group(1)) if follow else ''}"


def _marker_text(user: str) -> str:
    """Only the current question carries a marker: the conversation history in the same prompt must not."""
    if "Question: " in user:
        return user.rsplit("Question: ", 1)[1]
    if "Follow-up question: " in user:
        return user.rsplit("Follow-up question: ", 1)[1]
    return user


def build_raw_answer(messages: list[dict]) -> tuple[str, str | None]:
    """(raw model text, marker). The raw text may contain <thought> tags and 【n†…】 marks."""
    system, user = _system(messages), _last_user(messages)
    marker = (MARKER.search(_marker_text(user)) or [None, None])[1]
    if system.startswith("You rewrite a follow-up question"):
        return _rewrite(user), "rewrite"
    from app.services.retrieval_pipeline import HYDE_SYSTEM_PROMPT
    if system == HYDE_SYSTEM_PROMPT:
        return f"A passage that answers: {_clean(user)}", "hyde"

    q = _question(user)
    if marker == "slow":
        body = " ".join(f"Step {i} of the slow test answer explains {q} in a little more detail." for i in range(1, 9))
        return f"{body} [1]", marker
    if marker == "xss":
        return (
            f"Answer for {q}. <img src=x onerror=alert(1)> <script>alert(1)</script> "
            "[click me](javascript:alert(1)) Cited here [1]."
        ), marker
    if marker == "thought":
        return (
            f"<thought>I should look at the sources and then answer {q}.</thought>\n\n"
            f"Answer for {q}. It follows from the first source 【1†L9-L14】 and is confirmed by the second 【2】."
        ), marker
    return f"Test model answer for {q}. The knowledge base covers this [1] and adds detail [2].", marker


class FakeAdapter(BaseLLMAdapter):
    def __init__(self, provider_name: str = "fake", delay_ms: int = 0):
        self.provider_name = provider_name
        self.delay_s = max(0, delay_ms) / 1000

    def calculate_cost(self, input_tokens: int, output_tokens: int, model: str) -> float:
        return 0.0

    def is_available(self) -> bool:
        return True

    @staticmethod
    def _clean_text(raw: str) -> str:
        return CitationNormalizer.normalize_once(ThinkTagFilter.strip_once(raw, FAKE_TAGS))

    async def complete(self, messages: list[dict], model: str, **kwargs) -> LLMResponse:
        t0 = time.perf_counter()
        raw, marker = build_raw_answer(messages)
        if marker == "fail":
            raise ProviderServerError(500, "fake provider failure")
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        text = self._clean_text(raw)
        prompt_chars = sum(len(m.get("content", "")) for m in messages)
        return LLMResponse(
            text=text, model=model, provider=self.provider_name,
            input_tokens=max(1, prompt_chars // 4), output_tokens=max(1, len(text) // 4), cost=0.0,
            latency_ms=round((time.perf_counter() - t0) * 1000), tokens_estimated=True,
        )

    async def stream(self, messages: list[dict], model: str, **kwargs) -> AsyncGenerator[str, None]:
        raw, marker = build_raw_answer(messages)
        if marker == "fail":
            raise ProviderServerError(500, "fake provider failure")
        filt, citations = ThinkTagFilter(FAKE_TAGS), CitationNormalizer()
        per_word = SLOW_WORD_DELAY_S if marker == "slow" else self.delay_s
        pieces = [raw[i:i + CHUNK_CHARS] for i in range(0, len(raw), CHUNK_CHARS)]
        sent_chars = 0
        for piece in pieces:
            visible = citations.feed(filt.feed(piece))
            if visible:
                sent_chars += len(visible)
                yield visible
                if per_word:
                    await asyncio.sleep(per_word * len(visible) / 6)   # about one word's delay per 6 characters
        tail = citations.feed(filt.flush()) + citations.flush()
        if tail:
            yield tail
        usage_out = kwargs.get("usage_out")
        if usage_out is not None:
            usage_out.update(
                input_tokens=max(1, sum(len(m.get("content", "")) for m in messages) // 4),
                output_tokens=max(1, sent_chars // 4), reasoning_tokens=0,
            )
