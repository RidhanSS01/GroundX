"""frontend/src/test/kb_headings.json must match what the API computes for the real KB.

The frontend test renders every KB document and compares its heading ids with this file, so a
table of contents built from the API always links to a heading that exists. After editing KB
documents run `python scripts/dump_kb_headings.py`.
"""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_snapshot_is_current():
    spec = importlib.util.spec_from_file_location("dump_kb_headings", ROOT / "scripts" / "dump_kb_headings.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    saved = json.loads(Path(module.OUTPUT).read_text())
    assert saved == module.current_snapshot(), "KB headings changed: run `python scripts/dump_kb_headings.py` and commit the result"
