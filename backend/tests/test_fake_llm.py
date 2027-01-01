"""LLM_MODE=fake: a deterministic provider for end-to-end tests, impossible to enable in prod."""
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.adapters import ProviderRegistry
from app.adapters import fake as fake_module
from app.adapters.errors import ProviderServerError
from app.adapters.fake import FakeAdapter, build_raw_answer
from app.core.config import Settings
from app.services.rewrite import REWRITE_SYSTEM
from app.services.retrieval_pipeline import HYDE_SYSTEM_PROMPT

pytestmark = pytest.mark.asyncio


def answer_messages(question: str) -> list[dict]:
    return [{"role": "system", "content": "Answer from the context."}, {"role": "user", "content": f"Context:\n[1] a.md\ntext\n\nQuestion: {question}"}]


async def stream_text(adapter, messages, **kw) -> list[str]:
    return [piece async for piece in adapter.stream(messages, "m", **kw)]


class TestSafety:
    async def test_fake_mode_is_refused_in_prod(self):
        for env in ("prod", "PROD", "production"):
            with pytest.raises(ValidationError, match="not allowed"):
                Settings(LLM_MODE="fake", ENV=env)

    async def test_fake_mode_is_allowed_outside_prod_and_real_is_always_allowed(self):
        assert Settings(LLM_MODE="fake", ENV="dev").LLM_MODE == "fake"
        assert Settings(LLM_MODE="fake", ENV="staging").LLM_MODE == "fake"
        assert Settings(LLM_MODE="real", ENV="prod").LLM_MODE == "real"
        assert Settings().LLM_MODE == "real"

    async def test_unknown_mode_is_rejected(self):
        with pytest.raises(ValidationError):
            Settings(LLM_MODE="mock")

    async def test_the_registry_refuses_to_build_the_fake_adapter_in_prod_even_if_settings_were_bypassed(self, tmp_path):
        path = tmp_path / "providers.yaml"
        path.write_text("providers:\n  groq: {adapter: openai_compatible, base_url: http://x, api_key_env: GROQ_API_KEY}\n")
        bypassed = SimpleNamespace(LLM_MODE="fake", ENV="prod", OLLAMA_BASE_URL="", FAKE_LLM_DELAY_MS=0)
        with pytest.raises(RuntimeError, match="not allowed"):
            ProviderRegistry().load(str(path), bypassed)

    async def test_fake_mode_replaces_every_provider_and_enables_it_without_keys(self, tmp_path, monkeypatch):
        monkeypatch.delenv("GROQ_API_KEY", raising=False)
        path = tmp_path / "providers.yaml"
        path.write_text(
            "providers:\n  groq: {adapter: openai_compatible, base_url: http://x, api_key_env: GROQ_API_KEY}\n"
            "  claude: {adapter: anthropic, base_url: http://y, api_key_env: ANTHROPIC_API_KEY}\n"
        )
        reg = ProviderRegistry()
        reg.load(str(path), Settings(LLM_MODE="fake", ENV="dev"))
        assert all(isinstance(a, FakeAdapter) for a in reg.adapters.values())
        assert reg.is_enabled("groq") and reg.is_enabled("claude")
        assert reg.adapters["groq"].provider_name == "groq"


class TestBehaviour:
    async def test_the_default_answer_cites_two_sources_and_is_deterministic(self):
        a = FakeAdapter("groq")
        first = "".join(await stream_text(a, answer_messages("What is BFS?")))
        again = "".join(await stream_text(a, answer_messages("What is BFS?")))
        assert first == again
        assert "[1]" in first and "[2]" in first and "What is BFS?" in first
        assert (await a.complete(answer_messages("What is BFS?"), "m")).text == first

    async def test_thought_and_odd_citation_marks_are_cleaned_by_the_real_filters(self):
        a = FakeAdapter()
        text = "".join(await stream_text(a, answer_messages("Heaps? [[fake:thought]]")))
        assert "<thought>" not in text and "planning" not in text and "I should look" not in text
        assert "【" not in text and "[1]" in text and "[2]" in text
        assert (await a.complete(answer_messages("Heaps? [[fake:thought]]"), "m")).text == text
        assert "[[fake" not in text

    async def test_xss_marker_yields_markup_as_plain_text_for_the_ui_to_neutralise(self):
        text = "".join(await stream_text(FakeAdapter(), answer_messages("x [[fake:xss]]")))
        assert "<img src=x onerror=alert(1)>" in text and "<script>alert(1)</script>" in text and "javascript:alert(1)" in text

    async def test_slow_marker_streams_many_small_pieces_with_delays(self, monkeypatch):
        sleeps = []

        async def fake_sleep(s):
            sleeps.append(s)

        monkeypatch.setattr(fake_module.asyncio, "sleep", fake_sleep)
        pieces = await stream_text(FakeAdapter(), answer_messages("long [[fake:slow]]"))
        assert len(pieces) > 40 and len(sleeps) > 40 and sum(sleeps) > 3

    async def test_fail_marker_raises_a_provider_error_in_both_paths(self):
        a = FakeAdapter()
        with pytest.raises(ProviderServerError):
            await a.complete(answer_messages("[[fake:fail]]"), "m")
        with pytest.raises(ProviderServerError):
            await stream_text(a, answer_messages("[[fake:fail]]"))

    async def test_rewrite_prompt_gets_a_single_line_standalone_question(self):
        msgs = [
            {"role": "system", "content": REWRITE_SYSTEM},
            {"role": "user", "content": "Conversation so far:\nQ1: How does Bellman-Ford handle negative edges?\nA1: It relaxes edges.\n\nFollow-up question: And its space complexity?\n\nStandalone question:"},
        ]
        text = (await FakeAdapter().complete(msgs, "m")).text
        assert "\n" not in text and "Bellman-Ford" in text and "space complexity" in text and len(text) < 300

    async def test_hyde_prompt_echoes_the_question(self):
        msgs = [{"role": "system", "content": HYDE_SYSTEM_PROMPT}, {"role": "user", "content": "What is a heap?"}]
        assert "What is a heap?" in (await FakeAdapter().complete(msgs, "m")).text

    async def test_stream_reports_usage(self):
        usage = {}
        await stream_text(FakeAdapter(), answer_messages("q"), usage_out=usage)
        assert usage["input_tokens"] > 0 and usage["output_tokens"] > 0

    async def test_standalone_question_is_what_the_answer_is_about(self):
        raw, _ = build_raw_answer([
            {"role": "system", "content": "s"},
            {"role": "user", "content": "Context:\n[1] a\n\nQuestion: And its space?\nThe same question made standalone: What is the space complexity of Bellman-Ford?"},
        ])
        assert "space complexity of Bellman-Ford" in raw


class TestMarkerScope:
    async def test_a_marker_in_the_conversation_history_does_not_apply_to_the_next_question(self):
        history_prompt = [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "Conversation so far:\nUser: What is a heap? [[fake:xss]]\nAssistant: ok\n\nContext:\n[1] a\n\nQuestion: How do B-trees work?"},
        ]
        raw, marker = build_raw_answer(history_prompt)
        assert marker is None and "<img" not in raw and "How do B-trees work?" in raw

    async def test_the_marker_in_the_current_question_still_applies(self):
        prompt = [{"role": "system", "content": "s"}, {"role": "user", "content": "Context:\n[1] a\n\nQuestion: How do B-trees work? [[fake:xss]]"}]
        assert build_raw_answer(prompt)[1] == "xss"
