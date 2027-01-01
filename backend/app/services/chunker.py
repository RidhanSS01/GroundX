import re
from dataclasses import dataclass


@dataclass
class Chunk:
    text: str
    metadata: dict


HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)
CODE_FENCE_RE = re.compile(r"^```", re.MULTILINE)


def _token_estimate(text: str) -> int:
    return len(text.split())


def _protect_code_blocks(text: str) -> tuple[str, list[str]]:
    """Replace fenced code blocks with placeholders so they're never split."""
    blocks: list[str] = []

    def _replace(match):
        blocks.append(match.group(0))
        return f"\x00CODEBLOCK{len(blocks) - 1}\x00"

    protected = re.sub(
        r"^```[^\n]*\n.*?^```",
        _replace,
        text,
        flags=re.MULTILINE | re.DOTALL,
    )
    return protected, blocks


def _restore_code_blocks(text: str, blocks: list[str]) -> str:
    for i, block in enumerate(blocks):
        text = text.replace(f"\x00CODEBLOCK{i}\x00", block)
    return text


def _split_by_headings(text: str) -> list[tuple[int, str, str]]:
    """Split text into sections by markdown headings.

    Returns list of (heading_level, heading_text, section_body).
    Content before the first heading gets level=0, heading_text="".
    Headings with empty bodies are still included to maintain the heading hierarchy.
    """
    sections: list[tuple[int, str, str]] = []
    last_end = 0
    last_level = 0
    last_heading = ""

    for match in HEADING_RE.finditer(text):
        start = match.start()
        if start > last_end or last_end == 0:
            body = text[last_end:start].strip()
            if body or last_heading or sections:
                sections.append((last_level, last_heading, body))

        last_level = len(match.group(1))
        last_heading = match.group(2).strip()
        last_end = match.end()

    trailing = text[last_end:].strip()
    if trailing or last_heading:
        sections.append((last_level, last_heading, trailing))

    return sections


def _build_heading_path(heading_stack: list[tuple[int, str]]) -> str:
    """Build a '>' separated heading path from the ancestor stack."""
    if not heading_stack:
        return ""
    return " > ".join(h[1] for h in heading_stack)


def _split_oversized(text: str, chunk_size: int) -> list[str]:
    """Split an oversized block by paragraphs, then sentences, then words."""
    paragraphs = text.split("\n\n")
    if len(paragraphs) > 1:
        chunks: list[str] = []
        current = ""
        for para in paragraphs:
            candidate = (current + "\n\n" + para) if current else para
            if _token_estimate(candidate) <= chunk_size:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                if _token_estimate(para) > chunk_size:
                    chunks.extend(_split_oversized(para, chunk_size))
                else:
                    current = para
                    continue
                current = ""
        if current:
            chunks.append(current)
        return chunks

    sentences = re.split(r"(?<=[.!?])\s+", text)
    if len(sentences) > 1:
        chunks = []
        current = ""
        for sent in sentences:
            candidate = (current + " " + sent) if current else sent
            if _token_estimate(candidate) <= chunk_size:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                current = sent
        if current:
            chunks.append(current)
        return chunks

    words = text.split()
    return [" ".join(words[i:i + chunk_size]) for i in range(0, len(words), chunk_size)]


def _parent_heading(stack: list[tuple[int, str]], level: int) -> str:
    """Return the heading path for ancestors strictly above `level`."""
    ancestors = [h for h in stack if h[0] < level]
    return " > ".join(h[1] for h in ancestors) if ancestors else ""


def _h2_key(heading_path: str) -> str:
    """Extract the H2-level grouping key from a heading path.

    "Title > Section > Sub" → "Title > Section" (the H2 parent).
    "Title > Section" → "Title > Section" (this IS the H2).
    "Title" → "Title".
    """
    parts = heading_path.split(" > ")
    return " > ".join(parts[:2]) if len(parts) >= 2 else heading_path


def _merge_small_sections(
    sections: list[tuple[int, str, str, str]],
    chunk_size: int,
) -> list[tuple[str, str]]:
    """Merge adjacent small sections under the same parent heading.

    Input: list of (level, heading, body, heading_path) tuples from heading split.
    Output: list of (text, heading_path) tuples ready for chunking.

    Rules:
    - Adjacent sections with level > 2 merge if they share the same H2 parent
    - H2 boundaries (level <= 2) always start a new chunk
    - Merging stops when the combined size would exceed chunk_size
    - Code blocks are never split (they stay with their section)
    """
    if not sections:
        return []

    merged: list[tuple[str, str]] = []
    current_text = ""
    current_path = ""
    current_h2 = ""

    for level, heading, body, heading_path in sections:
        section_text = f"{'#' * level} {heading}\n\n{body}" if heading else body
        if not section_text.strip():
            continue

        h2 = _h2_key(heading_path)
        is_h2_boundary = level > 0 and level <= 2

        combined = (current_text + "\n\n" + section_text) if current_text else section_text
        buf_trivial = _token_estimate(current_text) < 15
        should_flush = current_text and (
            (is_h2_boundary and not buf_trivial)
            or (h2 != current_h2 and not buf_trivial)
            or _token_estimate(combined) > chunk_size
        )

        if should_flush:
            merged.append((current_text, current_path))
            current_text = section_text
            current_path = heading_path
            current_h2 = h2
        else:
            current_text = combined
            if not current_path:
                current_path = heading_path
            current_h2 = h2

    if current_text.strip():
        merged.append((current_text, current_path))

    return merged


def chunk_document(
    content: str,
    metadata: dict,
    chunk_size: int = 400,
    chunk_overlap: int = 50,
) -> list[Chunk]:
    """Split a markdown document into chunks with heading-path context.

    - Splits at markdown headings first
    - Merges adjacent small sections under the same parent heading
    - Never splits fenced code blocks
    - Prepends ancestor heading path as context
    - Falls back to paragraph/sentence/word splitting for oversized sections
    """
    protected, code_blocks = _protect_code_blocks(content)
    sections = _split_by_headings(protected)

    heading_stack: list[tuple[int, str]] = []
    annotated: list[tuple[int, str, str, str]] = []

    for level, heading, body in sections:
        if heading:
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, heading))

        heading_path = _build_heading_path(heading_stack)
        annotated.append((level, heading, body, heading_path))

    merged = _merge_small_sections(annotated, chunk_size)

    raw_chunks: list[str] = []
    raw_paths: list[str] = []
    for section_text, heading_path in merged:
        prefix = f"[{heading_path}]\n\n" if heading_path else ""
        full = prefix + section_text
        full = _restore_code_blocks(full, code_blocks)

        if _token_estimate(full) <= chunk_size:
            raw_chunks.append(full)
            raw_paths.append(heading_path)
        else:
            restored_section = _restore_code_blocks(section_text, code_blocks)
            prefix_tokens = _token_estimate(prefix) if prefix else 0
            sub_parts = _split_oversized(restored_section, chunk_size - prefix_tokens)
            for part in sub_parts:
                raw_chunks.append(prefix + part if prefix else part)
                raw_paths.append(heading_path)

    if not raw_chunks and content.strip():
        raw_chunks = [content.strip()]
        raw_paths = [""]

    chunks: list[Chunk] = []
    for i, text in enumerate(raw_chunks):
        if i > 0 and chunk_overlap > 0:
            prev_words = raw_chunks[i - 1].split()
            overlap_words = prev_words[-chunk_overlap:]
            text = " ".join(overlap_words) + "\n" + text

        chunks.append(Chunk(
            text=text.strip(),
            metadata={
                **metadata,
                "chunk_index": i,
                "total_chunks": len(raw_chunks),
                "heading_path": raw_paths[i],
            },
        ))

    return chunks
