"""Recall@k and nDCG@k in scripts/eval_retrieval.py, on rankings with values worked out by hand."""
import math
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))

from eval_retrieval import _ndcg_at_k, _recall_at_k, _split_by_source_count  # noqa: E402


def ranking(*files):
    return [SimpleNamespace(source_file=f) for f in files]


@pytest.mark.parametrize("files, expected, recall, ndcg", [
    (["a", "b", "x"], ["a", "b"], 1.0, 1.0),
    (["a", "x", "y"], ["a", "b"], 0.5, 1 / (1 + 1 / math.log2(3))),
    (["x", "a"], ["a"], 1.0, 1 / math.log2(3)),
    (["a", "a", "b"], ["a", "b"], 1.0, (1 + 0.5) / (1 + 1 / math.log2(3))),     # a repeat earns nothing
    (["x", "y"], ["a"], 0.0, 0.0),
    (["x", "x", "x", "x", "x", "a"], ["a"], 0.0, 0.0),                          # rank 6 is outside k=5
    ([], ["a"], 0.0, 0.0),
    (["a"], [], 0.0, 0.0),
])
def test_known_rankings(files, expected, recall, ndcg):
    assert _recall_at_k(ranking(*files), expected) == pytest.approx(recall)
    assert _ndcg_at_k(ranking(*files), expected) == pytest.approx(ndcg)


def test_split_separates_single_and_multi_source_queries():
    def row(sources, recall):
        return {"expected_sources": sources, "hit_at_5": 1, "recall_at_5": recall, "ndcg_at_5": recall}

    split = _split_by_source_count([
        row(["a"], 1.0), row(["a", "b"], 0.5), row(["a", "b", "c"], 1.0),
        {"expected_sources": ["a"], "recall_at_5": None},                       # answered before Layer 3
        {"query": "q", "error": "boom"},
    ])
    assert split["single_source"]["n"] == 1 and split["single_source"]["recall_at_5"] == 1.0
    assert split["multi_source"]["n"] == 2 and split["multi_source"]["recall_at_5"] == 0.75
