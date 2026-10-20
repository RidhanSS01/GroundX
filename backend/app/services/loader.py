import os
import re
from dataclasses import dataclass, field

import yaml


@dataclass
class Document:
    content: str
    metadata: dict = field(default_factory=dict)


SUPPORTED_EXTENSIONS = {".md", ".txt", ".html"}
FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)

REQUIRED_FRONTMATTER = {"domain", "topic", "title"}


class FrontmatterError(ValueError):
    """Raised when a document has missing or invalid frontmatter."""


def _parse_frontmatter(text: str, filepath: str) -> tuple[dict, str]:
    """Extract YAML frontmatter and body from text.

    Returns (metadata_dict, body_without_frontmatter).
    Raises FrontmatterError if frontmatter is missing or invalid.
    """
    match = FRONTMATTER_RE.match(text)
    if not match:
        raise FrontmatterError(f"Missing YAML frontmatter: {filepath}")

    raw = match.group(1)
    try:
        meta = yaml.safe_load(raw)
    except yaml.YAMLError as e:
        raise FrontmatterError(f"Invalid YAML frontmatter in {filepath}: {e}")

    if not isinstance(meta, dict):
        raise FrontmatterError(f"Frontmatter is not a mapping: {filepath}")

    missing = REQUIRED_FRONTMATTER - meta.keys()
    if missing:
        raise FrontmatterError(
            f"Missing required frontmatter keys {missing} in {filepath}"
        )

    body = text[match.end():]
    return meta, body


def load_documents(directory: str, require_frontmatter: bool = True) -> list[Document]:
    """Walk *directory*, parse each supported file, return Documents.

    When *require_frontmatter* is True (default), every .md file must have
    valid YAML frontmatter with at least domain/topic/title.  The parsed
    frontmatter fields are merged into ``metadata`` alongside filename/filepath.
    The document *content* is the body after the frontmatter block.
    """
    documents = []
    for root, _dirs, files in os.walk(directory):
        for filename in sorted(files):
            ext = os.path.splitext(filename)[1].lower()
            if ext not in SUPPORTED_EXTENSIONS:
                continue
            filepath = os.path.join(root, filename)
            with open(filepath, "r", encoding="utf-8") as f:
                text = f.read()

            rel_path = os.path.relpath(filepath, directory)
            meta = {"filename": rel_path, "filepath": filepath}

            if require_frontmatter and ext == ".md":
                fm, body = _parse_frontmatter(text, rel_path)
                meta.update(fm)
                content = body
            else:
                content = text

            documents.append(Document(content=content, metadata=meta))
    return documents
