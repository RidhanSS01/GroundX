"""Parent-section expansion: chunks cut by the real chunker, expanded from the source markdown."""
from types import SimpleNamespace

import pytest

from app.api import chat as chat_module
from app.services.chunker import chunk_document
from app.services.hybrid_search import ScoredChunk
from app.services.kb_library import KBLibrary
from app.services.section_expansion import expand_sections

CODE = "```python\ndef f(x):\n    # a comment\n\n    return x\n```"
SPLIT = "\n\n".join(" ".join(f"split{p}w{i}." for i in range(30)) for p in range(4))
HUGE = "\n\n".join(" ".join(f"huge{p}w{i}." for i in range(30)) for p in range(12))
BODY = f"""# Title

## What It Is

{" ".join(f"intro{i}" for i in range(40))}

## The `Split` Section

{SPLIT}

### Code

{CODE}

## Huge

{HUGE}
"""


@pytest.fixture
def library(tmp_path):
    (tmp_path / "doc.md").write_text(f"---\ndomain: dsa\ntopic: doc\ntitle: T\n---\n\n{BODY}")
    return KBLibrary(str(tmp_path))


def chunks_with(word):
    found = [
        ScoredChunk(text=c.text, source_file="doc.md", chunk_index=c.metadata["chunk_index"], similarity_score=0.9,
                    domain="dsa", heading_path=c.metadata["heading_path"])
        for c in chunk_document(BODY, {}, chunk_size=80, chunk_overlap=10)
    ]
    return [c for c in found if word in c.text.split("]\n\n", 1)[-1]]


def expand(chunks, library, max_tokens=200, context_max_tokens=2000):
    return expand_sections(chunks, library, max_tokens, context_max_tokens)


def test_a_fragment_becomes_its_full_section_with_code_intact(library):
    fragment = chunks_with("split0w0.")[0]
    [full] = expand([fragment], library)
    assert full.text.startswith("## The `Split` Section")
    assert all(f"split{p}w29." in full.text for p in range(4))
    assert CODE in full.text
    assert "intro" not in full.text and "huge" not in full.text
    assert "split3w0." not in fragment.text                       # the original chunk is not modified


def test_chunks_of_one_section_collapse_to_one_citation(library):
    first, second = chunks_with("split0w0.")[0], chunks_with("split3w0.")[0]
    other = chunks_with("intro0")[0]
    result = expand([first, second, other], library)
    assert [c.chunk_index for c in result] == [first.chunk_index, other.chunk_index]
    context = chat_module._build_messages("q", result)[1]["content"]
    assert "[1] doc.md" in context and "[2] doc.md" in context and "[3] doc.md" not in context


def test_title_glued_to_the_first_section_keeps_that_section(library):
    chunk = chunks_with("intro0")[0]
    assert chunk.heading_path == "Title"                          # the chunker stores the title's path only
    [full] = expand([chunk], library)
    assert full.text.startswith("# Title\n\n## What It Is") and "intro39" in full.text


def test_oversized_section_is_left_as_chunks(library):
    chunks = chunks_with("huge0w0.") + chunks_with("huge11w0.")
    assert len(chunks) == 2 and expand(chunks, library) == chunks


def test_context_ceiling_falls_back_to_the_raw_chunk(library):
    chunks = chunks_with("split0w0.")
    assert expand(chunks, library, context_max_tokens=100) == chunks


def test_text_that_no_longer_matches_the_file_is_left_alone(library):
    chunk = chunks_with("split0w0.")[0]
    chunk.text = chunk.text.replace("split0w5.", "edited")
    assert expand([chunk], library) == [chunk]
    chunk.source_file = "gone.md"
    assert expand([chunk], library) == [chunk]


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [False, True])
async def test_chat_expands_only_when_enabled(monkeypatch, library, enabled):
    first, second = chunks_with("split0w0.")[0], chunks_with("split3w0.")[0]

    async def fake_pipeline(**kwargs):
        return SimpleNamespace(chunks=[first, second], chunks_used=2)

    monkeypatch.setattr(chat_module, "retrieval_pipeline", fake_pipeline)
    state = SimpleNamespace(kb_library=library, **dict.fromkeys(
        ("embedding_service", "qdrant", "intent_matcher", "anchor_matcher", "registry", "mongodb")))
    settings = chat_module.get_settings().model_copy(update={"SECTION_EXPANSION_ENABLED": enabled})
    request = SimpleNamespace(app=SimpleNamespace(state=state))
    result = await chat_module._run_retrieval(request, "q", None, settings)
    assert result.chunks_used == len(result.chunks) == (1 if enabled else 2)
    assert ("split3w29." in chat_module._format_sources(result.chunks)[0]["text"]) is enabled
