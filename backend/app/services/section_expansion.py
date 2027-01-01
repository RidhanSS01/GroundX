"""Parent-section expansion: give the model the whole H2 section a chunk was cut from.

The text comes from the source markdown, not from sibling chunks: stored chunks start with a 50-word
overlap that crosses section boundaries and flattens code. Sections are found with the chunker's own
heading splitter, so their keys match the `heading_path` stored with each chunk.
"""
from dataclasses import replace

from app.services.chunker import (
    _build_heading_path,
    _h2_key,
    _protect_code_blocks,
    _restore_code_blocks,
    _split_by_headings,
    _token_estimate,
)
from app.services.hybrid_search import ScoredChunk
from app.services.kb_library import KBLibrary

# The chunker glues a leading section shorter than this (usually a bare "# Title") onto the next one.
_TRIVIAL_TOKENS = 15


def h2_sections(body: str) -> dict[str, str]:
    """{H2 key: full section text} for a markdown body."""
    protected, code_blocks = _protect_code_blocks(body)
    stack: list[tuple[int, str]] = []
    parts: dict[str, list[str]] = {}
    for level, heading, text in _split_by_headings(protected):
        if heading:
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, heading))
        section = f"{'#' * level} {heading}\n\n{text}".strip() if heading else text
        parts.setdefault(_h2_key(_build_heading_path(stack)), []).append(section)
    sections = {k: _restore_code_blocks("\n\n".join(v), code_blocks) for k, v in parts.items()}

    keys = list(sections)
    if len(keys) > 1 and _token_estimate(sections[keys[0]]) < _TRIVIAL_TOKENS:
        # Its chunk is stored under the title's path but holds the first H2: both keys mean that section.
        sections[keys[0]] = sections[keys[1]] = f"{sections[keys[0]]}\n\n{sections[keys[1]]}"
    return sections


def _own_text(chunk: ScoredChunk) -> str:
    """The chunk without its overlap prefix and "[heading path]" line."""
    return chunk.text.split(f"[{chunk.heading_path}]\n\n", 1)[-1]


def _contains(section: str, text: str) -> bool:
    return " ".join(text.split()) in " ".join(section.split())


def expand_sections(
    chunks: list[ScoredChunk], library: KBLibrary, max_tokens: int, context_max_tokens: int,
) -> list[ScoredChunk]:
    """Replace each chunk's text with its full H2 section; chunks of one section collapse into the first.

    A chunk is kept as it is when its section is larger than max_tokens, when expanding would take the
    context over context_max_tokens, or when the section does not contain the chunk's own text (the
    file changed since it was ingested)."""
    bodies = {d.filename: d.body for d in library.docs()}
    sections = {f: h2_sections(bodies[f]) for f in {c.source_file for c in chunks} if f in bodies}

    result: list[ScoredChunk] = []
    emitted: set[tuple[str, str]] = set()
    remaining = context_max_tokens - sum(_token_estimate(c.text) for c in chunks)
    for chunk in chunks:
        raw_tokens = _token_estimate(chunk.text)
        section = sections.get(chunk.source_file, {}).get(_h2_key(chunk.heading_path))
        if section is None or not _contains(section, _own_text(chunk)):
            result.append(chunk)
            continue
        if (chunk.source_file, section) in emitted:
            remaining += raw_tokens
            continue
        growth = _token_estimate(section) - raw_tokens
        if _token_estimate(section) > max_tokens or growth > max(remaining, 0):
            result.append(chunk)
            continue
        emitted.add((chunk.source_file, section))
        remaining -= growth
        result.append(replace(chunk, text=section))
    return result
