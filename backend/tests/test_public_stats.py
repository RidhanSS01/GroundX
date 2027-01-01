"""GET /api/public/stats reads real eval results and KB files; it never invents numbers."""
import json

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api import public as public_module
from app.api.public import router
from app.services.kb_library import KBLibrary
from app.services.public_stats import latest_eval

pytestmark = pytest.mark.asyncio


def run(label, hit=0.9759, fp=0, fp_total=24, refused=10, ood=10, n=136, ts="2026-10-21T21:29:34", domains_filter=None, metrics=True):
    data = {
        "label": label, "timestamp": ts, "config": {"domains_filter": domains_filter},
        "per_query": [{}] * n,
    }
    if metrics:
        data["metrics"] = {
            "hit_at_5": hit, "mrr": 0.87, "false_positive_count": fp, "hard_negative_total": fp_total,
            "ood_refused": refused, "ood_total": ood,
            "layer_distribution": {"intent": 16, "anchor": 27, "full_search": 83},
        }
    return data


def write(dirpath, name, data):
    (dirpath / name).write_text(json.dumps(data))


def kb(tmp_path):
    root = tmp_path / "kb"
    (root / "databases").mkdir(parents=True)
    (root / "python").mkdir()
    for domain, topic, reviewed in (("databases", "a", "true"), ("databases", "b", "false"), ("python", "c", "false")):
        (root / domain / f"{topic}.md").write_text(
            f"---\ndomain: {domain}\ntopic: {topic}\ntitle: T {topic}\nreviewed: {reviewed}\n---\n\n# T\n\nbody words here\n"
        )
    return KBLibrary(str(root))


class TestLatestEval:
    async def test_picks_the_newest_full_run(self, tmp_path):
        write(tmp_path, "2026-10-20_a.json", run("old", hit=0.90, ts="2026-10-20T10:00:00"))
        write(tmp_path, "2026-10-21_b.json", run("new", hit=0.9759, ts="2026-10-21T10:00:00"))
        got = latest_eval(str(tmp_path))
        assert got["label"] == "new" and got["hit_at_5"] == 0.9759 and got["date"] == "2026-10-21"
        assert got["question_count"] == 136
        assert got["hard_negative_false_positives"] == {"count": 0, "total": 24}
        assert got["ood_refusal"] == {"refused": 10, "total": 10}
        assert got["fast_path"] == {"count": 43, "of": 126}

    async def test_skips_files_without_retrieval_metrics(self, tmp_path):
        write(tmp_path, "2026-10-21_b.json", run("good", ts="2026-10-21T10:00:00"))
        write(tmp_path, "2026-10-23_rewrite.json", {"label": "rewrite", "summary": {}, "rows": []})
        write(tmp_path, "2026-10-22_nometrics.json", run("nometrics", metrics=False, ts="2026-10-22T10:00:00"))
        assert latest_eval(str(tmp_path))["label"] == "good"

    async def test_skips_runs_limited_to_some_domains(self, tmp_path):
        write(tmp_path, "a.json", run("full", ts="2026-10-20T10:00:00"))
        write(tmp_path, "b.json", run("filtered", n=136, ts="2026-10-22T10:00:00", domains_filter=["dsa"]))
        write(tmp_path, "c.json", run("slice", n=78, ts="2026-10-23T10:00:00"))     # fewer questions: a slice
        assert latest_eval(str(tmp_path))["label"] == "full"

    async def test_nothing_usable_returns_none(self, tmp_path):
        assert latest_eval(str(tmp_path)) is None
        assert latest_eval(str(tmp_path / "missing")) is None
        (tmp_path / "broken.json").write_text("{not json")
        assert latest_eval(str(tmp_path)) is None


@pytest.fixture
def app(tmp_path, monkeypatch):
    results = tmp_path / "results"
    results.mkdir()
    write(results, "2026-10-21_run.json", run("7a1-reingest"))
    monkeypatch.setattr(public_module, "resolve_path", lambda rel: str(results))
    a = FastAPI()
    a.include_router(router)
    a.state.kb_library = kb(tmp_path)
    a.state.results_dir = results
    now = {"t": 1000.0}
    a.state.clock = lambda: now["t"]
    a.state.now = now
    return a


async def get(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        return await c.get("/api/public/stats")


async def test_returns_eval_numbers_and_real_doc_counts_for_enabled_domains_only(app):
    r = await get(app)
    assert r.status_code == 200
    body = r.json()
    assert body["eval"]["hit_at_5"] == 0.9759 and body["eval"]["question_count"] == 136
    counts = {d["id"]: d["doc_count"] for d in body["domains"]}
    assert counts["databases"] == 2 and counts["dsa"] == 0 and "python" not in counts      # python is disabled
    assert body["document_count"] == 2


async def test_is_cached_for_an_hour_then_refreshed(app):
    first = (await get(app)).json()["eval"]["label"]
    write(app.state.results_dir, "2026-10-24_newer.json", run("newer", ts="2026-10-24T10:00:00"))
    app.state.now["t"] += 3599
    assert (await get(app)).json()["eval"]["label"] == first
    app.state.now["t"] += 2
    assert (await get(app)).json()["eval"]["label"] == "newer"


async def test_missing_results_is_503_and_not_cached(app):
    for f in app.state.results_dir.iterdir():
        f.unlink()
    r = await get(app)
    assert r.status_code == 503
    write(app.state.results_dir, "2026-10-24_x.json", run("recovered", ts="2026-10-24T10:00:00"))
    assert (await get(app)).json()["eval"]["label"] == "recovered"      # the failure was not cached
