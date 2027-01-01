"""kb_version derives from chunk content and is refreshed when BM25 is rebuilt."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.admin import router as admin_router
from app.auth.deps import require_admin
from app.services.kb_version import compute_kb_version, kb_version_from_chunks


class FakeQdrant:
    def __init__(self, chunks):
        self.chunks = chunks

    async def scroll(self, collection_name, limit, offset, with_payload, with_vectors):
        points = [
            SimpleNamespace(payload={"filename": f, "chunk_index": i, "text": t})
            for (f, i), t in self.chunks.items()
        ]
        return points, None


class FakeBM25:
    async def build(self, qdrant, collection):
        return len(qdrant.chunks)


def test_empty_corpus_has_empty_version():
    assert kb_version_from_chunks({}) == ""


def test_version_is_stable_and_order_independent():
    a = kb_version_from_chunks({"a.md:0": "x", "b.md:0": "y"})
    b = kb_version_from_chunks({"b.md:0": "y", "a.md:0": "x"})
    assert a == b and len(a) == 16


def test_chunk_text_change_alters_version():
    base = kb_version_from_chunks({"a.md:0": "x", "a.md:1": "y"})
    assert kb_version_from_chunks({"a.md:0": "x", "a.md:1": "y2"}) != base


def test_rechunking_with_unchanged_file_alters_version():
    one_chunk = kb_version_from_chunks({"a.md:0": "x y"})
    two_chunks = kb_version_from_chunks({"a.md:0": "x", "a.md:1": "y"})
    assert one_chunk != two_chunks


@pytest.mark.asyncio
async def test_rebuild_bm25_recomputes_kb_version_without_restart(monkeypatch):
    qdrant = FakeQdrant({("a.md", 0): "alpha"})
    app = FastAPI()
    app.include_router(admin_router)
    app.dependency_overrides[require_admin] = lambda: None  # auth is covered in test_authorization
    app.state.qdrant = qdrant
    app.state.bm25_index = FakeBM25()
    app.state.kb_version = await compute_kb_version(qdrant, "kb_chunks")
    before = app.state.kb_version
    assert before

    qdrant.chunks[("a.md", 0)] = "alpha changed"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/admin/rebuild-bm25")

    assert resp.status_code == 200
    assert app.state.kb_version != before
    assert resp.json()["kb_version"] == app.state.kb_version
    assert app.state.kb_version == kb_version_from_chunks({"a.md:0": "alpha changed"})


def test_marking_a_document_reviewed_changes_the_version_and_unreviewed_hashes_as_before():
    chunks = {"a.md:0": "x", "b.md:0": "y"}
    base = kb_version_from_chunks(chunks)
    assert kb_version_from_chunks(chunks, set()) == base           # nothing reviewed: unchanged algorithm
    assert kb_version_from_chunks(chunks, {"a.md:0"}) != base
    assert kb_version_from_chunks(chunks, {"a.md:0"}) != kb_version_from_chunks(chunks, {"b.md:0"})


@pytest.mark.asyncio
async def test_compute_reads_the_reviewed_flag_from_the_payload():
    class Q:
        def __init__(self, reviewed):
            self.reviewed = reviewed

        async def scroll(self, collection_name, limit, offset, with_payload, with_vectors):
            return [SimpleNamespace(payload={"filename": "a.md", "chunk_index": 0, "text": "x", "reviewed": self.reviewed})], None

    assert await compute_kb_version(Q(False), "c") == kb_version_from_chunks({"a.md:0": "x"})
    assert await compute_kb_version(Q(True), "c") == kb_version_from_chunks({"a.md:0": "x"}, {"a.md:0"})
