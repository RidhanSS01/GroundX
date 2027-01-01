"""Cross-reference resolution inside retrieval_pipeline, with fakes."""
import pytest

from app.services import retrieval_pipeline as rp
from app.services.hybrid_search import ScoredChunk, _search_filter
from app.services.kb_library import KBLibrary

from .test_retrieval_pipeline import BM25, Anchor, Embedding, Intent

pytestmark = pytest.mark.asyncio

RELATED = {"a.md": ["b.md", "c.md", "d.md"]}


def chunk(source, i, score):
    return ScoredChunk(text=f"{source} {i}", source_file=source, chunk_index=i, similarity_score=score,
                       chunk_id=f"{source}:{i}", domain="dsa")


class Reranker:
    def __init__(self, scores):
        self.scores, self.calls = scores, 0

    async def rerank(self, query, chunks):
        self.calls += 1
        return sorted(((c, self.scores[c.chunk_id]) for c in chunks), key=lambda p: p[1], reverse=True)


async def run(monkeypatch, main, linked, *, enabled=True, domains=None, **kwargs):
    """main / linked: {(file, index): rerank score} for the main search and for the related documents."""
    searches = []

    async def fake_semantic(*a, domains=None, filenames=None, **k):
        searches.append({"domains": domains, "filenames": filenames})
        pool = main if filenames is None else {k: v for k, v in linked.items() if k[0] in filenames}
        return [chunk(f, i, 0.5) for f, i in pool]

    monkeypatch.setattr(rp, "semantic_search", fake_semantic)
    reranker = Reranker({f"{f}:{i}": s for (f, i), s in {**main, **linked}.items()})
    result = await rp.retrieval_pipeline(
        query="q", embedding_service=Embedding(), qdrant_client=None, intent_matcher=Intent(),
        anchor_matcher=Anchor(), collection_name="c", registry=None, db=None, top_k=5,
        relevance_threshold=0.2, hyde_threshold=0.0, reranker=reranker, bm25_index=BM25([]),
        related_map=RELATED, xref_enabled=enabled, domains=domains, **kwargs,
    )
    return result, searches, reranker


def ids(result):
    return [c.chunk_id for c in result.chunks]


async def test_related_chunk_above_the_threshold_is_admitted_and_marked(monkeypatch):
    r, searches, _ = await run(monkeypatch, {("a.md", 0): 0.9}, {("b.md", 0): 0.8}, domains=["dsa"])
    assert ids(r) == ["a.md:0", "b.md:0"] and r.chunks_used == 2
    assert [c.via_xref for c in r.chunks] == [False, True]
    assert r.chunks[1].similarity_score == 0.8
    assert searches[1] == {"domains": ["dsa"], "filenames": {"b.md", "c.md", "d.md"}}   # the domain filter still applies


async def test_related_chunk_below_the_threshold_is_rejected(monkeypatch):
    r, _, _ = await run(monkeypatch, {("a.md", 0): 0.9}, {("b.md", 0): 0.34})
    assert ids(r) == ["a.md:0"]


async def test_best_chunk_per_file_and_at_most_max_added(monkeypatch):
    linked = {("b.md", 0): 0.6, ("b.md", 1): 0.8, ("c.md", 0): 0.7, ("d.md", 0): 0.5}
    r, _, _ = await run(monkeypatch, {("a.md", 0): 0.9}, linked)
    assert ids(r) == ["a.md:0", "b.md:1", "c.md:0"]


async def test_full_result_swaps_out_the_weakest_repeated_file_and_keeps_every_file(monkeypatch):
    main = {("a.md", 0): 0.95, ("a.md", 1): 0.9, ("x.md", 0): 0.85, ("y.md", 0): 0.8, ("z.md", 0): 0.5}
    r, _, _ = await run(monkeypatch, main, {("b.md", 0): 0.7, ("c.md", 0): 0.6})
    # a.md:1 makes room for b.md; then every file has one chunk, so c.md is not admitted.
    assert sorted(ids(r)) == ["a.md:0", "b.md:0", "x.md:0", "y.md:0", "z.md:0"]
    assert ids(r)[-1] == "b.md:0"


async def test_out_of_scope_query_is_refused_without_following_links(monkeypatch):
    r, searches, reranker = await run(monkeypatch, {("a.md", 0): 0.1}, {("b.md", 0): 0.9})
    assert r.chunks == [] and len(searches) == 1 and reranker.calls == 1


async def test_disabled_by_default_flag_changes_nothing(monkeypatch):
    r, searches, reranker = await run(monkeypatch, {("a.md", 0): 0.9}, {("b.md", 0): 0.8}, enabled=False)
    assert ids(r) == ["a.md:0"] and len(searches) == 1 and reranker.calls == 1


async def test_search_filter_combines_domains_and_filenames():
    assert _search_filter(None) is None
    both = _search_filter(["dsa"], {"b.md", "a.md"}).must
    assert [(c.key, c.match.any) for c in both] == [("domain", ["dsa"]), ("filename", ["a.md", "b.md"])]


async def test_related_map_resolves_links_and_drops_unknown_ones(tmp_path):
    for topic, related in (("one", "[x/two, x/ghost, x/one, bad]"), ("two", "[]")):
        (tmp_path / f"{topic}-file.md").write_text(
            f"---\ndomain: x\ntopic: {topic}\ntitle: T\nrelated: {related}\n---\n\n# T\n")
    assert KBLibrary(str(tmp_path)).related_map() == {"one-file.md": ["two-file.md"], "two-file.md": []}
