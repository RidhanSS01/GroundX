"""Edit the `reviewed` / `last_reviewed` frontmatter of a knowledge-base document.

One function shared by `scripts/kb_review.py --mark/--unmark` and the dev-only
`POST /api/admin/kb/review`, so both change a file the same way.

Only those two frontmatter lines are touched. Lines are matched from their start, because a
looser pattern for `reviewed:` also matches the tail of `last_reviewed:` (the old script did,
and turned `last_reviewed: null` into `last_reviewed: false` when un-marking).
"""
import re
from datetime import date
from pathlib import Path

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_REVIEWED_LINE = re.compile(r"^reviewed:.*$", re.MULTILINE)
_LAST_REVIEWED_LINE = re.compile(r"^last_reviewed:.*$", re.MULTILINE)


class ReviewError(ValueError):
    """The file is missing or has no frontmatter."""


def update_frontmatter_text(text: str, reviewed: bool, today: date) -> str:
    match = FRONTMATTER_RE.match(text)
    if not match:
        raise ReviewError("no frontmatter")
    fm = match.group(1)
    reviewed_line = f"reviewed: {'true' if reviewed else 'false'}"
    # Un-marking clears the date: "unreviewed, last reviewed on X" would read as a contradiction.
    last_line = f"last_reviewed: {today.isoformat() if reviewed else 'null'}"

    fm = _REVIEWED_LINE.sub(reviewed_line, fm) if _REVIEWED_LINE.search(fm) else f"{fm}\n{reviewed_line}"
    fm = _LAST_REVIEWED_LINE.sub(last_line, fm) if _LAST_REVIEWED_LINE.search(fm) else f"{fm}\n{last_line}"
    # Splice only the frontmatter group so every other byte (including the blank line after it) is kept.
    return text[:match.start(1)] + fm + text[match.end(1):]


def set_reviewed(path: str | Path, reviewed: bool, today: date | None = None) -> bool:
    """Rewrite the file in place. Returns True when the file changed."""
    path = Path(path)
    if not path.is_file():
        raise ReviewError(f"file not found: {path.name}")
    old = path.read_text(encoding="utf-8")
    new = update_frontmatter_text(old, reviewed, today or date.today())
    if new == old:
        return False
    path.write_text(new, encoding="utf-8")
    return True
