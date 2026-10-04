from dataclasses import dataclass


@dataclass
class Chunk:
    text: str
    metadata: dict


SEPARATORS = ["\n\n", "\n", ". ", " "]


def _token_estimate(text: str) -> int:
    return len(text.split())


def _split_on_separator(text: str, separator: str) -> list[str]:
    parts = text.split(separator)
    return [p for p in parts if p.strip()]


def _recursive_split(text: str, chunk_size: int, sep_index: int = 0) -> list[str]:
    if _token_estimate(text) <= chunk_size:
        return [text]

    if sep_index >= len(SEPARATORS):
        words = text.split()
        chunks = []
        for i in range(0, len(words), chunk_size):
            chunks.append(" ".join(words[i:i + chunk_size]))
        return chunks

    separator = SEPARATORS[sep_index]
    parts = _split_on_separator(text, separator)

    if len(parts) <= 1:
        return _recursive_split(text, chunk_size, sep_index + 1)

    chunks = []
    current = ""
    for part in parts:
        candidate = (current + separator + part) if current else part
        if _token_estimate(candidate) <= chunk_size:
            current = candidate
        else:
            if current:
                chunks.append(current)
            if _token_estimate(part) > chunk_size:
                chunks.extend(_recursive_split(part, chunk_size, sep_index + 1))
            else:
                current = part
                continue
            current = ""
    if current:
        chunks.append(current)

    return chunks


def chunk_document(
    content: str,
    metadata: dict,
    chunk_size: int = 400,
    chunk_overlap: int = 50,
) -> list[Chunk]:
    raw_chunks = _recursive_split(content, chunk_size)

    chunks = []
    for i, text in enumerate(raw_chunks):
        if i > 0 and chunk_overlap > 0:
            prev_words = raw_chunks[i - 1].split()
            overlap_words = prev_words[-chunk_overlap:]
            text = " ".join(overlap_words) + " " + text

        chunks.append(Chunk(
            text=text.strip(),
            metadata={
                **metadata,
                "chunk_index": i,
                "total_chunks": len(raw_chunks),
            },
        ))

    return chunks
