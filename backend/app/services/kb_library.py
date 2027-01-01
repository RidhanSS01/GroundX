"""Read-only view of the knowledge base files for the public library.

The markdown files under KB_DIR are the source of truth for what a reader sees (title, tags,
level, review state, the text itself); Qdrant holds the same content cut into chunks for search.
Parsed documents are cached per file and re-read when a file's modification time changes, so an
edit (for example the dev-only review toggle) shows up on the next request without a restart.

Documents are looked up by (domain, topic) from their frontmatter, never by joining request
input into a path, so there is no way to read a file outside KB_DIR.
"""
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import date

import yaml

from app.services.loader import FrontmatterError, _parse_frontmatter

_SAFE_SEGMENT = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")


def is_safe_segment(value: str) -> bool:
    return bool(_SAFE_SEGMENT.match(value or ""))


@dataclass
class KBDoc:
    filename: str
    domain: str
    topic: str
    title: str
    level: str | None
    tags: list[str]
    reviewed: bool
    last_reviewed: str | None
    word_count: int
    related_raw: list[str]
    references: list[str]
    body: str = field(repr=False, default="")

    def summary(self) -> dict:
        return {
            "filename": self.filename, "domain": self.domain, "topic": self.topic, "title": self.title,
            "level": self.level, "tags": self.tags, "reviewed": self.reviewed,
            "last_reviewed": self.last_reviewed, "word_count": self.word_count,
        }


class _Slugger:
    """GitHub-style heading slugs (what rehype-slug produces on the page): lowercase, drop
    punctuation, spaces to hyphens, repeated headings get -1, -2…"""

    def __init__(self):
        self.seen: dict[str, int] = {}

    def slug(self, text: str) -> str:
        base = re.sub(r"[^\w\- ]", "", text.lower()).replace(" ", "-")
        n = self.seen.get(base)
        if n is None:
            self.seen[base] = 0
            return base
        while True:
            n += 1
            candidate = f"{base}-{n}"
            if candidate not in self.seen:
                self.seen[base] = n
                self.seen[candidate] = 0
                return candidate


def extract_headings(body: str) -> list[dict]:
    """[{level, text, slug}] for every ATX heading outside code fences, in document order."""
    slugger = _Slugger()
    headings = []
    in_fence = False
    for line in body.splitlines():
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = _HEADING.match(line)
        if not m:
            continue
        text = _LINK.sub(r"\1", m.group(2))
        text = re.sub(r"[`*]|(?<!\w)_|_(?!\w)|~~", "", text).strip()
        headings.append({"level": len(m.group(1)), "text": text, "slug": slugger.slug(text)})
    return headings


def _as_date_str(value) -> str | None:
    if value in (None, "", "null"):
        return None
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _http_urls(values) -> list[str]:
    return [v for v in (values or []) if isinstance(v, str) and re.match(r"^https?://\S+$", v)]


class KBLibrary:
    def __init__(self, root: str):
        self.root = os.path.abspath(root)
        self._cache: dict[str, tuple[tuple[int, int], KBDoc | None]] = {}
        self._lock = threading.Lock()

    def _walk(self) -> list[str]:
        paths = []
        for dirpath, _dirs, files in os.walk(self.root):
            for name in sorted(files):
                if name.endswith(".md"):
                    paths.append(os.path.join(dirpath, name))
        return sorted(paths)

    def _parse(self, path: str) -> KBDoc | None:
        rel = os.path.relpath(path, self.root)
        try:
            with open(path, encoding="utf-8") as f:
                meta, body = _parse_frontmatter(f.read(), rel)
        except (FrontmatterError, OSError, UnicodeDecodeError):
            return None
        tags = meta.get("tags") or []
        related = meta.get("related") or []
        return KBDoc(
            filename=rel.replace(os.sep, "/"),
            domain=str(meta["domain"]), topic=str(meta["topic"]), title=str(meta["title"]),
            level=str(meta["level"]) if meta.get("level") else None,
            tags=[str(t) for t in tags] if isinstance(tags, list) else [],
            reviewed=meta.get("reviewed") is True,
            last_reviewed=_as_date_str(meta.get("last_reviewed")),
            word_count=len(body.split()),
            related_raw=[str(r) for r in related] if isinstance(related, list) else [],
            references=_http_urls(meta.get("references")),
            body=body,
        )

    def docs(self) -> list[KBDoc]:
        with self._lock:
            result, live = [], set()
            for path in self._walk():
                st = os.stat(path)
                sig = (st.st_mtime_ns, st.st_size)
                live.add(path)
                cached = self._cache.get(path)
                if cached is None or cached[0] != sig:
                    cached = (sig, self._parse(path))
                    self._cache[path] = cached
                if cached[1] is not None:
                    result.append(cached[1])
            for gone in set(self._cache) - live:
                del self._cache[gone]
            return result

    def get(self, domain: str, topic: str) -> KBDoc | None:
        if not (is_safe_segment(domain) and is_safe_segment(topic)):
            return None
        for doc in self.docs():
            if doc.domain == domain and doc.topic == topic:
                return doc
        return None

    @staticmethod
    def _resolve_related(doc: KBDoc, by_key: dict[tuple[str, str], KBDoc]) -> list[KBDoc]:
        """The documents a doc's `related:` entries point to; unknown targets and self-links are dropped."""
        targets = []
        for ref in doc.related_raw:
            parts = ref.strip().strip("/").split("/")
            if len(parts) < 2:
                continue
            target = by_key.get((parts[0], parts[-1]))
            if target and target is not doc:
                targets.append(target)
        return targets

    def related_map(self) -> dict[str, list[str]]:
        """filename -> filenames of its `related:` documents, for cross-reference resolution."""
        docs = self.docs()
        by_key = {(d.domain, d.topic): d for d in docs}
        return {d.filename: [t.filename for t in self._resolve_related(d, by_key)] for d in docs}

    def detail(self, domain: str, topic: str) -> dict | None:
        doc = self.get(domain, topic)
        if doc is None:
            return None
        by_key = {(d.domain, d.topic): d for d in self.docs()}
        related = [
            {"domain": t.domain, "topic": t.topic, "title": t.title} for t in self._resolve_related(doc, by_key)
        ]
        return {
            **doc.summary(), "markdown": doc.body, "headings": extract_headings(doc.body),
            "related": related, "references": doc.references,
        }

    def stats_by_domain(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for d in self.docs():
            s = out.setdefault(d.domain, {"doc_count": 0, "reviewed_count": 0})
            s["doc_count"] += 1
            s["reviewed_count"] += 1 if d.reviewed else 0
        return out
