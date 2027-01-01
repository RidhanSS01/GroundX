import hashlib

from qdrant_client import AsyncQdrantClient


def kb_version_from_chunks(chunks: dict[str, str], reviewed: frozenset[str] | set[str] = frozenset()) -> str:
    """Hash of {chunk_id: chunk_text}; any change to the corpus or its chunking changes it.

    Chunks of a reviewed document hash differently from the same text unreviewed, so marking a
    document reviewed changes the version (cached answers carry the reviewed flag of their
    sources, so they must not outlive it). A corpus with nothing reviewed hashes exactly as it
    did before this flag was part of the version."""
    if not chunks:
        return ""
    h = hashlib.sha256()
    for chunk_id in sorted(chunks):
        text_hash = hashlib.sha256(chunks[chunk_id].encode()).hexdigest()
        suffix = ":reviewed" if chunk_id in reviewed else ""
        h.update(f"{chunk_id}:{text_hash}{suffix}".encode())
    return h.hexdigest()[:16]


async def compute_kb_version(qdrant: AsyncQdrantClient, collection_name: str) -> str:
    chunks: dict[str, str] = {}
    reviewed: set[str] = set()
    offset = None
    while True:
        results, next_offset = await qdrant.scroll(
            collection_name=collection_name,
            limit=256,
            offset=offset,
            with_payload=["filename", "chunk_index", "text", "reviewed"],
            with_vectors=False,
        )
        for point in results:
            filename = point.payload.get("filename", "")
            if filename:
                chunk_id = f"{filename}:{point.payload.get('chunk_index', 0)}"
                chunks[chunk_id] = point.payload.get("text", "")
                if point.payload.get("reviewed") is True:
                    reviewed.add(chunk_id)
        if next_offset is None:
            break
        offset = next_offset

    return kb_version_from_chunks(chunks, reviewed)
