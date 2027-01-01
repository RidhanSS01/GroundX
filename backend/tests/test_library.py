"""Library API: domains, docs, document detail, problem reports, and the dev-only review toggle."""
import os
import time
from types import SimpleNamespace

import pytest
import pytest_asyncio

from app.api import admin as admin_module
from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.kb import router as kb_router
from app.core.config import Settings
from app.services.kb_library import KBLibrary, extract_headings
from app.services.kb_version import compute_kb_version

from .auth_helpers import World
from .fake_qdrant import FakeBM25, FakeEmbedding, FakeQdrant

pytestmark = pytest.mark.asyncio

INDEXING = """---
domain: databases
topic: indexing
title: "Database Indexing"
level: intermediate
tags: [indexing, b-tree]
related: [databases/query-optimization, databases/ghost, dsa/arrays]
references:
  - https://en.wikipedia.org/wiki/Database_index
  - javascript:alert(1)
reviewed: false
last_reviewed: null
---

# Database Indexing

An index finds rows fast.

## How Indexes Work

Text.

```sql
-- a comment, not a heading
## not a heading either
```

## `B-Tree` Indexes

### Range **queries**

## How Indexes Work
"""

OPT = """---
domain: databases
topic: query-optimization
title: "Query Optimization"
level: beginner
tags: [sql]
reviewed: true
last_reviewed: 2026-10-01
---

# Query Optimization

Use EXPLAIN.
"""

ARRAYS = """---
domain: dsa
topic: arrays
title: "Arrays"
level: beginner
tags: [arrays]
reviewed: false
last_reviewed: null
---

# Arrays

Contiguous memory.
"""

HIDDEN = """---
domain: python
topic: gil
title: "The GIL"
reviewed: false
last_reviewed: null
---

# The GIL
"""


@pytest.fixture
def kb_root(tmp_path):
    root = tmp_path / "kb"
    for rel, text in (
        ("databases/indexing.md", INDEXING), ("databases/query-optimization.md", OPT),
        ("dsa/algorithms/arrays.md", ARRAYS), ("python/gil.md", HIDDEN),
    ):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


@pytest.fixture
def world(kb_root):
    w = World([auth_router, kb_router, admin_router])
    w.app.state.kb_library = KBLibrary(str(kb_root))
    return w


@pytest_asyncio.fixture
async def guest(world):
    async with world.client() as c:
        yield c


@pytest_asyncio.fixture
async def admin(world):
    c, uid = await world.user_client("root@example.com", "Root", role="admin")
    yield c
    await c.aclose()


class TestHeadings:
    async def test_headings_skip_code_fences_and_strip_markup_and_dedupe_slugs(self):
        hs = extract_headings(INDEXING.split("---\n", 2)[2])
        assert [(h["level"], h["text"], h["slug"]) for h in hs] == [
            (1, "Database Indexing", "database-indexing"),
            (2, "How Indexes Work", "how-indexes-work"),
            (2, "B-Tree Indexes", "b-tree-indexes"),
            (3, "Range queries", "range-queries"),
            (2, "How Indexes Work", "how-indexes-work-1"),
        ]

    async def test_slug_matches_github_rules(self):
        hs = extract_headings("# A & B: C/D?\n## Hello, World!\n## snake_case name\n")
        assert [h["slug"] for h in hs] == ["a--b-cd", "hello-world", "snake_case-name"]


class TestDomainsAndDocs:
    async def test_domains_have_real_counts_and_review_percentage(self, guest):
        r = await guest.get("/api/kb/domains")
        by_id = {d["id"]: d for d in r.json()["domains"]}
        assert by_id["databases"]["doc_count"] == 2 and by_id["databases"]["reviewed_count"] == 1
        assert by_id["databases"]["reviewed_pct"] == 50
        assert by_id["dsa"]["doc_count"] == 1 and by_id["caching"]["doc_count"] == 0
        assert "python" not in by_id                       # disabled domain

    async def test_docs_list_has_the_fields_the_library_needs(self, guest):
        r = await guest.get("/api/kb/docs?domain=databases")
        docs = {d["topic"]: d for d in r.json()["docs"]}
        assert set(docs) == {"indexing", "query-optimization"} and r.json()["total"] == 2
        d = docs["query-optimization"]
        assert d["title"] == "Query Optimization" and d["level"] == "beginner" and d["tags"] == ["sql"]
        assert d["reviewed"] is True and d["last_reviewed"] == "2026-10-01" and d["word_count"] > 0
        assert docs["indexing"]["reviewed"] is False and docs["indexing"]["last_reviewed"] is None

    async def test_unfiltered_list_excludes_disabled_domains(self, guest):
        topics = {d["topic"] for d in (await guest.get("/api/kb/docs")).json()["docs"]}
        assert topics == {"indexing", "query-optimization", "arrays"}


class TestDocDetail:
    async def test_detail_has_markdown_headings_and_only_existing_related_docs(self, guest):
        r = await guest.get("/api/kb/docs/databases/indexing")
        assert r.status_code == 200
        d = r.json()
        assert d["markdown"].startswith("# Database Indexing") and "## How Indexes Work" in d["markdown"]
        assert d["headings"][1]["slug"] == "how-indexes-work"
        assert d["related"] == [
            {"domain": "databases", "topic": "query-optimization", "title": "Query Optimization"},
            {"domain": "dsa", "topic": "arrays", "title": "Arrays"},
        ]                                                    # databases/ghost does not exist
        assert d["references"] == ["https://en.wikipedia.org/wiki/Database_index"]   # javascript: dropped

    @pytest.mark.parametrize("path", [
        "/api/kb/docs/databases/nope", "/api/kb/docs/nope/indexing", "/api/kb/docs/python/gil",
        "/api/kb/docs/databases/..%2F..%2Fetc%2Fpasswd", "/api/kb/docs/databases/Indexing",
        "/api/kb/docs/..%2Fdatabases/indexing",
    ])
    async def test_unknown_or_unsafe_is_404(self, guest, path):
        assert (await guest.get(path)).status_code == 404

    async def test_an_edit_on_disk_shows_up_without_restart(self, guest, kb_root):
        await guest.get("/api/kb/docs/databases/indexing")
        p = kb_root / "databases" / "indexing.md"
        before = os.stat(p).st_mtime_ns
        p.write_text(INDEXING.replace("An index finds rows fast.", "Changed text."))
        os.utime(p, ns=(before + 10_000_000, before + 10_000_000))
        assert "Changed text." in (await guest.get("/api/kb/docs/databases/indexing")).json()["markdown"]


class TestReport:
    async def test_guest_can_report_and_it_is_stored_untriaged(self, world, guest):
        r = await world.post(guest, "/api/kb/docs/databases/indexing/report", {"reason": "incorrect", "note": " B-trees are wrong "})
        assert r.status_code == 200
        doc = world.db.kb_reports.docs[0]
        assert (doc["domain"], doc["topic"], doc["reason"], doc["note"]) == ("databases", "indexing", "incorrect", "B-trees are wrong")
        assert doc["status"] == "untriaged" and doc["user_id"] is None and doc["guest_id"]

    async def test_signed_in_user_is_recorded(self, world):
        c, uid = await world.user_client("r@example.com", "R")
        r = await world.post(c, "/api/kb/docs/dsa/arrays/report", {"reason": "outdated"})
        assert r.status_code == 200 and world.db.kb_reports.docs[0]["user_id"] == uid
        await c.aclose()

    async def test_validation(self, world, guest):
        url = "/api/kb/docs/databases/indexing/report"
        assert (await world.post(guest, url, {"reason": "spam"})).status_code == 422
        assert (await world.post(guest, url, {"reason": "unclear", "note": "x" * 1001})).status_code == 422
        assert (await world.post(guest, "/api/kb/docs/databases/ghost/report", {"reason": "unclear"})).status_code == 404
        assert (await world.post(guest, "/api/kb/docs/python/gil/report", {"reason": "unclear"})).status_code == 404

    async def test_csrf_is_required(self, guest):
        r = await guest.post("/api/kb/docs/databases/indexing/report", json={"reason": "unclear"})
        assert r.status_code == 403

    async def test_a_person_is_limited_to_ten_reports_an_hour(self, world, guest):
        url = "/api/kb/docs/databases/indexing/report"
        codes = [(await world.post(guest, url, {"reason": "unclear"})).status_code for _ in range(11)]
        assert codes[:10] == [200] * 10 and codes[10] == 429
        world.clock.advance(3601)
        assert (await world.post(guest, url, {"reason": "unclear"})).status_code == 200


@pytest.fixture
def review_env(world, kb_root, monkeypatch):
    qdrant = FakeQdrant()
    world.app.state.qdrant = qdrant
    world.app.state.embedding_service = FakeEmbedding()
    world.app.state.bm25_index = FakeBM25()
    world.app.state.kb_version = ""

    async def seed():
        # What `scripts/ingest.py` would have stored, via the same code path.
        from app.services.kb_ingest import build_points, load_document
        from app.core.config import get_settings
        docs = [load_document(str(kb_root), "databases/indexing.md"), load_document(str(kb_root), "databases/query-optimization.md")]
        for p in build_points(docs, world.app.state.embedding_service, get_settings()):
            qdrant.points[p.id] = SimpleNamespace(id=p.id, vector=p.vector, payload=p.payload)
        world.app.state.kb_version = await compute_kb_version(qdrant, "kb_chunks")

    cleared = []

    async def fake_clear(db):
        cleared.append(True)
        return 0

    monkeypatch.setattr(admin_module, "clear_cache", fake_clear)
    return SimpleNamespace(qdrant=qdrant, seed=seed, cleared=cleared)


class TestReviewToggle:
    async def test_marking_reviewed_updates_file_qdrant_kb_version_bm25_and_cache(self, world, admin, review_env, kb_root):
        await review_env.seed()
        before = world.app.state.kb_version
        r = await world.post(admin, "/api/admin/kb/review", {"domain": "databases", "topic": "indexing", "reviewed": True})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["reviewed"] is True and body["last_reviewed"] and body["chunks"] > 0
        assert body["previous_kb_version"] == before and body["kb_version"] != before
        assert world.app.state.kb_version == body["kb_version"]
        text = (kb_root / "databases" / "indexing.md").read_text()
        assert "\nreviewed: true\n" in text and "last_reviewed: null" not in text
        flags = {p.payload["reviewed"] for p in review_env.qdrant.points.values() if p.payload["filename"] == "databases/indexing.md"}
        assert flags == {True}
        other = {p.payload["reviewed"] for p in review_env.qdrant.points.values() if p.payload["filename"] == "databases/query-optimization.md"}
        assert other == {True}                                  # untouched file keeps its own flag
        assert world.app.state.bm25_index.builds == 1 and review_env.cleared == [True]
        shown = (await admin.get("/api/kb/docs/databases/indexing")).json()
        assert shown["reviewed"] is True and shown["last_reviewed"] == body["last_reviewed"]
        assert all(isinstance(p.payload.get("last_reviewed"), (str, type(None))) for p in review_env.qdrant.points.values())

    async def test_unmarking_restores_the_original_version(self, world, admin, review_env):
        await review_env.seed()
        original = world.app.state.kb_version
        await world.post(admin, "/api/admin/kb/review", {"domain": "databases", "topic": "indexing", "reviewed": True})
        r = await world.post(admin, "/api/admin/kb/review", {"domain": "databases", "topic": "indexing", "reviewed": False})
        assert r.json()["reviewed"] is False and r.json()["last_reviewed"] is None
        assert r.json()["kb_version"] == original              # same text, same flags: same version

    async def test_only_that_file_is_re_ingested(self, world, admin, review_env):
        await review_env.seed()
        ids_before = {k for k, p in review_env.qdrant.points.items() if p.payload["filename"] == "databases/query-optimization.md"}
        await world.post(admin, "/api/admin/kb/review", {"domain": "databases", "topic": "indexing", "reviewed": True})
        assert review_env.qdrant.upserts >= 1
        ids_after = {k for k, p in review_env.qdrant.points.items() if p.payload["filename"] == "databases/query-optimization.md"}
        assert ids_before == ids_after

    async def test_outside_dev_it_is_forbidden_and_changes_nothing(self, world, admin, review_env, kb_root, monkeypatch):
        monkeypatch.setattr(admin_module, "get_settings", lambda: Settings(ENV="prod"))
        before = (kb_root / "databases" / "indexing.md").read_text()
        r = await world.post(admin, "/api/admin/kb/review", {"domain": "databases", "topic": "indexing", "reviewed": True})
        assert r.status_code == 403
        assert (kb_root / "databases" / "indexing.md").read_text() == before

    async def test_unknown_doc_is_404_and_non_admins_are_refused(self, world, admin, guest, review_env):
        assert (await world.post(admin, "/api/admin/kb/review", {"domain": "databases", "topic": "ghost", "reviewed": True})).status_code == 404
        assert (await world.post(guest, "/api/admin/kb/review", {"domain": "databases", "topic": "indexing", "reviewed": True})).status_code == 401
        user, _ = await world.user_client("plain@example.com", "P")
        assert (await world.post(user, "/api/admin/kb/review", {"domain": "databases", "topic": "indexing", "reviewed": True})).status_code == 403
        await user.aclose()
