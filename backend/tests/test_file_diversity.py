"""File diversity inside retrieval_pipeline: a missing file already among the reranked candidates is swapped in."""
import pytest

from .test_xref_resolution import ids, run

pytestmark = pytest.mark.asyncio

ON = {"enabled": False, "file_diversity_enabled": True}     # cross-references off
# Five strong chunks from two files fill the top 5; b.md and c.md are ranked below them.
MAIN = {("a.md", 0): 0.99, ("a.md", 1): 0.98, ("a.md", 2): 0.97, ("x.md", 0): 0.96, ("x.md", 1): 0.95}


async def test_missing_files_replace_the_weakest_repeats_without_a_second_search(monkeypatch):
    r, searches, reranker = await run(monkeypatch, {**MAIN, ("b.md", 0): 0.5, ("c.md", 0): 0.4}, {}, **ON)
    assert ids(r) == ["a.md:0", "a.md:1", "x.md:0", "b.md:0", "c.md:0"]
    assert [c.source_file for c in r.chunks if c.via_diversity] == ["b.md", "c.md"]
    assert not any(c.via_xref for c in r.chunks)
    assert len(searches) == 1 and reranker.calls == 1


async def test_chunks_below_the_threshold_stay_out(monkeypatch):
    r, _, _ = await run(monkeypatch, {**MAIN, ("b.md", 0): 0.34}, {}, **ON)
    assert {c.source_file for c in r.chunks} == {"a.md", "x.md"}


async def test_at_most_max_added_and_one_chunk_per_file(monkeypatch):
    extra = {("b.md", 0): 0.6, ("b.md", 1): 0.59, ("c.md", 0): 0.5, ("d.md", 0): 0.4}
    r, _, _ = await run(monkeypatch, {**MAIN, **extra}, {}, **ON)
    assert [c.chunk_id for c in r.chunks if c.via_diversity] == ["b.md:0", "c.md:0"] and len(r.chunks) == 5


async def test_off_by_default_and_out_of_scope_queries_stay_refused(monkeypatch):
    r, _, _ = await run(monkeypatch, {**MAIN, ("b.md", 0): 0.5}, {}, enabled=False)
    assert {c.source_file for c in r.chunks} == {"a.md", "x.md"}
    refused, _, _ = await run(monkeypatch, {("a.md", 0): 0.1, ("b.md", 0): 0.09}, {}, **ON)
    assert refused.chunks == []
