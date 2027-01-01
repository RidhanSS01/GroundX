"""Chunk, embed and store knowledge-base documents in Qdrant.

Shared by `scripts/ingest.py` (whole corpus) and the dev-only review endpoint (one file), so
both write exactly the same points: same ids, same payload.
"""
import asyncio
import hashlib
import json
import os
import uuid
from datetime import date, datetime

from qdrant_client.models import FieldCondition, Filter, MatchValue, PointStruct

from app.services.chunker import chunk_document
from app.services.loader import Document, _parse_frontmatter

NAMESPACE = uuid.UUID("b7e23ec2-9a0f-4b5d-8c1a-3f6d7e8a9b0c")
UPSERT_BATCH = 100


def chunk_id(relative_path: str, chunk_index: int) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{relative_path}:{chunk_index}"))


def document_hash(doc: Document) -> str:
    """Hash of everything that ends up in the stored payload: the text AND the frontmatter.

    Hashing only the body meant that flipping `reviewed: true` never looked like a change, so an
    incremental ingest left the old flag in Qdrant."""
    meta = {k: v for k, v in doc.metadata.items() if k not in ("filepath", "filename")}
    blob = doc.content + "\n---\n" + json.dumps(meta, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _json_safe(meta: dict) -> dict:
    """YAML turns `2026-10-24` into a date; the payload must be plain JSON."""
    return {k: (v.isoformat() if isinstance(v, (date, datetime)) else v) for k, v in meta.items()}


def build_points(docs: list[Document], embedding_service, settings) -> list[PointStruct]:
    """Chunk the documents and embed all chunks in one batch (CPU-bound: call from a thread)."""
    pairs = []
    for doc in docs:
        rel = doc.metadata["filename"]
        for chunk in chunk_document(
            doc.content, doc.metadata, chunk_size=settings.CHUNK_SIZE, chunk_overlap=settings.CHUNK_OVERLAP,
        ):
            pairs.append((rel, doc, chunk))
    if not pairs:
        return []
    vectors = embedding_service.embed([chunk.text for _, _, chunk in pairs])
    return [
        PointStruct(
            id=chunk_id(rel, chunk.metadata["chunk_index"]),
            vector=vector,
            payload={
                "text": chunk.text, **_json_safe(chunk.metadata),
                "content_hash": document_hash(doc), "embedding_model": settings.EMBEDDING_MODEL,
            },
        )
        for (rel, doc, chunk), vector in zip(pairs, vectors)
    ]


async def delete_file_chunks(qdrant, collection: str, filename: str) -> None:
    await qdrant.delete(
        collection_name=collection,
        points_selector=Filter(must=[FieldCondition(key="filename", match=MatchValue(value=filename))]),
    )


async def upsert_points(qdrant, collection: str, points: list[PointStruct]) -> None:
    for start in range(0, len(points), UPSERT_BATCH):
        await qdrant.upsert(collection_name=collection, points=points[start:start + UPSERT_BATCH])


async def reingest_file(qdrant, collection: str, embedding_service, settings, doc: Document) -> int:
    """Replace one file's chunks. Returns the number of chunks written."""
    points = await asyncio.to_thread(build_points, [doc], embedding_service, settings)
    await delete_file_chunks(qdrant, collection, doc.metadata["filename"])
    await upsert_points(qdrant, collection, points)
    return len(points)


def load_document(kb_root: str, relative_path: str) -> Document:
    """One KB file as the loader would return it (same metadata keys as `load_documents`)."""
    filepath = os.path.join(kb_root, relative_path)
    with open(filepath, encoding="utf-8") as f:
        meta, body = _parse_frontmatter(f.read(), relative_path)
    return Document(content=body, metadata={"filename": relative_path, "filepath": filepath, **meta})
