"""The shared review function: it edits only `reviewed` and `last_reviewed`."""
from datetime import date

import pytest

from app.services.kb_review import ReviewError, set_reviewed, update_frontmatter_text

TODAY = date(2026, 10, 24)
DOC = """---
domain: databases
topic: indexing
title: "Database Indexing"
level: intermediate
tags: [indexing, b-tree]
related: [databases/query-optimization]
reviewed: false
last_reviewed: null
---

# Database Indexing

reviewed: false in the body must stay untouched.
"""


def test_mark_sets_flag_and_date_and_leaves_everything_else():
    out = update_frontmatter_text(DOC, True, TODAY)
    assert "reviewed: true\n" in out and "last_reviewed: 2026-10-24\n" in out
    assert out.split("---\n", 2)[2] == DOC.split("---\n", 2)[2]          # body unchanged, incl. the literal line
    for kept in ('title: "Database Indexing"', "tags: [indexing, b-tree]", "related: [databases/query-optimization]"):
        assert kept in out


def test_unmark_clears_the_date_and_does_not_corrupt_last_reviewed():
    """The old script's `reviewed:\\s*\\w+` also matched inside `last_reviewed: null` and wrote `last_reviewed: false`."""
    marked = update_frontmatter_text(DOC, True, TODAY)
    out = update_frontmatter_text(marked, False, TODAY)
    assert "\nreviewed: false\n" in out
    assert "last_reviewed: null\n" in out and "last_reviewed: false" not in out


def test_unmarking_an_unreviewed_doc_keeps_a_null_date():
    out = update_frontmatter_text(DOC, False, TODAY)
    assert "last_reviewed: null" in out and "last_reviewed: false" not in out


def test_missing_keys_are_added():
    bare = "---\ndomain: dsa\ntopic: x\ntitle: X\n---\n\nBody\n"
    out = update_frontmatter_text(bare, True, TODAY)
    assert "reviewed: true" in out and "last_reviewed: 2026-10-24" in out


def test_no_frontmatter_is_an_error(tmp_path):
    f = tmp_path / "a.md"
    f.write_text("# no frontmatter\n")
    with pytest.raises(ReviewError):
        set_reviewed(f, True)
    with pytest.raises(ReviewError):
        set_reviewed(tmp_path / "missing.md", True)


def test_set_reviewed_reports_whether_the_file_changed(tmp_path):
    f = tmp_path / "a.md"
    f.write_text(DOC)
    assert set_reviewed(f, True, TODAY) is True
    assert set_reviewed(f, True, TODAY) is False
    assert set_reviewed(f, False, TODAY) is True
