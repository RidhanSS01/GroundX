"""【n†…】 → [n], streaming-safe."""
import json

import httpx
import pytest
import respx

from app.adapters.citation_normalizer import CitationNormalizer
from app.adapters.openai_compatible import OpenAICompatibleAdapter

N = CitationNormalizer


def stream(chunks):
    n = CitationNormalizer()
    return "".join(n.feed(c) for c in chunks) + n.flush()


CASES = [
    ("see 【1†L9-L14】 and 【2】.", "see [1] and [2]."),
    ("【1†L9-L14】【3†x】", "[1][3]"),
    ("a【12†L1】b", "a[12]b"),
    ("no citations here [1]", "no citations here [1]"),
    ("【Note】 stays", "【Note】 stays"),
    ("【123】 three digits stay", "【123】 three digits stay"),
    ("【1x】 stays", "【1x】 stays"),
    ("【】 empty stays", "【】 empty stays"),
    ("【1†multi\nline】 stays", "【1†multi\nline】 stays"),
    ("【x【1†a】", "【x[1]"),
    ("【【2】", "【[2]"),
    ("dangling 【1†abc", "dangling 【1†abc"),
    ("lone 【", "lone 【"),
    ("【1†" + "z" * 80 + "】", "【1†" + "z" * 80 + "】"),
    ("【1†中文】 unicode inside", "[1] unicode inside"),
]


@pytest.mark.parametrize("text,expected", CASES)
def test_whole_text(text, expected):
    assert N.normalize_once(text) == expected
    assert stream([text]) == expected


@pytest.mark.parametrize("text,expected", CASES)
def test_split_at_every_position(text, expected):
    for cut in range(1, len(text)):
        assert stream([text[:cut], text[cut:]]) == expected, (text, cut)


@pytest.mark.parametrize("text,expected", CASES)
def test_one_character_at_a_time(text, expected):
    assert stream(list(text)) == expected


def test_streaming_matches_non_streaming_on_complete_text():
    for text, _ in CASES:
        assert stream(list(text)) == stream([text])


def test_flush_releases_a_held_partial():
    n = CitationNormalizer()
    assert n.feed("end 【1†L") == "end "
    assert n.flush() == "【1†L"
    assert n.flush() == ""


def _sse(*events):
    lines = [f"data: {json.dumps(e)}" for e in events] + ["data: [DONE]"]
    return httpx.Response(200, text="\n\n".join(lines), headers={"content-type": "text/event-stream"})


@pytest.fixture
def adapter():
    return OpenAICompatibleAdapter(provider_name="p", base_url="https://api.test.com/v1", api_key="k")


@pytest.mark.asyncio
class TestAdapterIntegration:
    @respx.mock
    async def test_stream_applies_think_filter_then_citation_normalizer(self, adapter):
        respx.post("https://api.test.com/v1/chat/completions").mock(return_value=_sse(
            {"choices": [{"delta": {"content": "<thou"}}]},
            {"choices": [{"delta": {"content": "ght>plan</thought>Binary search halves 【1†L9"}}]},
            {"choices": [{"delta": {"content": "-L14】 the range 【2】."}}]},
        ))
        reasoning = {"inline_tags": ["think", "thought"]}
        text = "".join([t async for t in adapter.stream([{"role": "user", "content": "q"}], "m", reasoning=reasoning)])
        assert text == "Binary search halves [1] the range [2]."

    @respx.mock
    async def test_stream_releases_a_held_tail(self, adapter):
        respx.post("https://api.test.com/v1/chat/completions").mock(return_value=_sse(
            {"choices": [{"delta": {"content": "x is less than <"}}]},
        ))
        text = "".join([t async for t in adapter.stream([{"role": "user", "content": "q"}], "m")])
        assert text == "x is less than <"

    @respx.mock
    async def test_complete_applies_both(self, adapter):
        respx.post("https://api.test.com/v1/chat/completions").mock(return_value=httpx.Response(200, json={
            "choices": [{"message": {"content": "<thought>hmm</thought>Answer 【1†L2-L3】."}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 5},
        }))
        resp = await adapter.complete([{"role": "user", "content": "q"}], "m", reasoning={"inline_tags": ["think", "thought"]})
        assert resp.text == "Answer [1]."

    @respx.mock
    async def test_without_inline_tags_only_think_is_filtered(self, adapter):
        respx.post("https://api.test.com/v1/chat/completions").mock(return_value=httpx.Response(200, json={
            "choices": [{"message": {"content": "<think>a</think><thought>kept</thought>Hi"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        }))
        resp = await adapter.complete([{"role": "user", "content": "q"}], "m")
        assert resp.text == "<thought>kept</thought>Hi"
