"""Tests for the response cache keyed on kb_version and domains."""
import pytest
import pytest_asyncio

from app.services.cache import find_cached_response, store_response


class FakeCollection:
    def __init__(self):
        self.docs = []

    async def insert_one(self, doc):
        doc["_id"] = f"id_{len(self.docs)}"
        self.docs.append(doc)

    def find(self, query_filter, projection=None):
        results = []
        for doc in self.docs:
            match = True
            for k, v in query_filter.items():
                if isinstance(v, dict) and "$in" in v:           # Mongo semantics: a missing field matches None
                    ok = doc.get(k) in v["$in"]
                else:
                    ok = doc.get(k) == v
                if not ok:
                    match = False
                    break
            if match:
                results.append(doc)
        return FakeCursor(results)

    async def update_one(self, filter_, update):
        pass


class FakeCursor:
    def __init__(self, docs):
        self._docs = docs
        self._idx = 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._idx >= len(self._docs):
            raise StopAsyncIteration
        doc = self._docs[self._idx]
        self._idx += 1
        return doc


class FakeDB:
    def __init__(self):
        self._collections = {}

    def __getitem__(self, name):
        if name not in self._collections:
            self._collections[name] = FakeCollection()
        return self._collections[name]


EMBEDDING_A = [1.0, 0.0, 0.0]
EMBEDDING_B = [0.0, 1.0, 0.0]


@pytest.fixture
def db():
    return FakeDB()


@pytest.mark.asyncio
class TestCacheKeying:
    async def test_same_version_same_domains_hits(self, db):
        await store_response(
            db, "what is binary search?", EMBEDDING_A,
            "Binary search is...", [], "model-a", {"input": 10, "output": 5},
            embedding_model="bge", kb_version="abc123", domains=["dsa"],
        )
        result = await find_cached_response(
            db, EMBEDDING_A, threshold=0.9,
            embedding_model="bge", kb_version="abc123", domains=["dsa"],
        )
        assert result is not None
        assert result["response_text"] == "Binary search is..."

    async def test_different_version_misses(self, db):
        await store_response(
            db, "what is binary search?", EMBEDDING_A,
            "Binary search is...", [], "model-a", {"input": 10, "output": 5},
            embedding_model="bge", kb_version="abc123", domains=["dsa"],
        )
        result = await find_cached_response(
            db, EMBEDDING_A, threshold=0.9,
            embedding_model="bge", kb_version="def456", domains=["dsa"],
        )
        assert result is None

    async def test_different_domains_misses(self, db):
        await store_response(
            db, "what is an index?", EMBEDDING_A,
            "An index is...", [], "model-a", {"input": 10, "output": 5},
            embedding_model="bge", kb_version="abc123", domains=["dsa"],
        )
        result = await find_cached_response(
            db, EMBEDDING_A, threshold=0.9,
            embedding_model="bge", kb_version="abc123", domains=["databases"],
        )
        assert result is None

    async def test_no_domains_vs_domains_misses(self, db):
        await store_response(
            db, "what is binary search?", EMBEDDING_A,
            "Binary search is...", [], "model-a", {"input": 10, "output": 5},
            embedding_model="bge", kb_version="abc123", domains=None,
        )
        result = await find_cached_response(
            db, EMBEDDING_A, threshold=0.9,
            embedding_model="bge", kb_version="abc123", domains=["dsa"],
        )
        assert result is None

    async def test_no_version_matches_no_version(self, db):
        await store_response(
            db, "what is binary search?", EMBEDDING_A,
            "Binary search is...", [], "model-a", {"input": 10, "output": 5},
            embedding_model="bge", kb_version="", domains=None,
        )
        result = await find_cached_response(
            db, EMBEDDING_A, threshold=0.9,
            embedding_model="bge",
        )
        assert result is not None

    async def test_domains_entry_not_served_to_unfiltered_query(self, db):
        await store_response(
            db, "what is an index?", EMBEDDING_A,
            "An index is...", [], "model-a", {"input": 10, "output": 5},
            embedding_model="bge", kb_version="abc123", domains=["databases"],
        )
        result = await find_cached_response(
            db, EMBEDDING_A, threshold=0.9,
            embedding_model="bge", kb_version="abc123", domains=None,
        )
        assert result is None

    async def test_empty_domains_equals_no_domains(self, db):
        await store_response(
            db, "what is binary search?", EMBEDDING_A,
            "Binary search is...", [], "model-a", {"input": 10, "output": 5},
            embedding_model="bge", kb_version="abc123", domains=None,
        )
        result = await find_cached_response(
            db, EMBEDDING_A, threshold=0.9,
            embedding_model="bge", kb_version="abc123", domains=[],
        )
        assert result is not None


def test_normalize_domains():
    from app.api.chat import _normalize_domains

    assert _normalize_domains(None) is None
    assert _normalize_domains([]) is None
    assert _normalize_domains(["", "  "]) is None
    assert _normalize_domains(["dsa", "databases", "dsa"]) == ["databases", "dsa"]
    assert _normalize_domains([" dsa "]) == ["dsa"]


@pytest.mark.asyncio
class TestCacheStyle:
    """Spoken answers are short and plain; an entry made for one style is never served to the other."""

    async def test_a_voice_entry_is_not_served_to_a_text_question_and_the_reverse(self, db):
        await store_response(db, "q", EMBEDDING_A, "Spoken answer.", [], "m", {}, embedding_model="bge", kb_version="v", style="voice")
        await store_response(db, "q", EMBEDDING_A, "Written answer with **markdown**.", [], "m", {}, embedding_model="bge", kb_version="v")
        spoken = await find_cached_response(db, EMBEDDING_A, threshold=0.9, embedding_model="bge", kb_version="v", style="voice")
        written = await find_cached_response(db, EMBEDDING_A, threshold=0.9, embedding_model="bge", kb_version="v")
        assert spoken["response_text"] == "Spoken answer."
        assert written["response_text"] == "Written answer with **markdown**."

    async def test_a_text_question_never_sees_a_voice_only_entry(self, db):
        await store_response(db, "q", EMBEDDING_A, "Spoken answer.", [], "m", {}, embedding_model="bge", kb_version="v", style="voice")
        assert await find_cached_response(db, EMBEDDING_A, threshold=0.9, embedding_model="bge", kb_version="v") is None

    async def test_entries_from_before_styles_existed_count_as_written(self, db):
        db["response_cache"].docs.append({
            "_id": "old", "query_embedding": EMBEDDING_A, "response_text": "Old entry", "sources": [], "model_used": "m",
            "tokens_used": {}, "embedding_model": "bge", "kb_version": "v", "domains": None,
        })
        assert (await find_cached_response(db, EMBEDDING_A, threshold=0.9, embedding_model="bge", kb_version="v"))["response_text"] == "Old entry"
        assert await find_cached_response(db, EMBEDDING_A, threshold=0.9, embedding_model="bge", kb_version="v", style="voice") is None
