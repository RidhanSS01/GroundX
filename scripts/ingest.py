#!/usr/bin/env python3
"""Ingest documents into Qdrant with idempotent incremental support.

Default mode is incremental: only changed/new files are re-embedded.
Use --rebuild to drop the collection and re-ingest everything.

Usage:
    python scripts/ingest.py                # incremental
    python scripts/ingest.py --rebuild      # full rebuild
"""
import argparse
import asyncio
import hashlib
import os
import sys
import time
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings
from app.services.chunker import chunk_document
from app.services.embeddings import EmbeddingService
from app.services.loader import load_documents
from app.services.vector_store import ensure_collection

from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    FieldCondition,
    Filter,
    MatchValue,
    PointStruct,
)

NAMESPACE = uuid.UUID("b7e23ec2-9a0f-4b5d-8c1a-3f6d7e8a9b0c")


def _content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _compute_kb_version(file_hashes: dict[str, str]) -> str:
    pairs = sorted(file_hashes.items())
    h = hashlib.sha256()
    for path, chash in pairs:
        h.update(f"{path}:{chash}".encode())
    return h.hexdigest()[:16]


def _chunk_id(relative_path: str, chunk_index: int) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{relative_path}:{chunk_index}"))


async def _get_existing_file_hashes(qdrant, collection_name):
    """Scroll all points and return {filename: content_hash}."""
    file_hashes: dict[str, str] = {}
    offset = None
    while True:
        results, next_offset = await qdrant.scroll(
            collection_name=collection_name,
            limit=256,
            offset=offset,
            with_payload=["filename", "content_hash"],
            with_vectors=False,
        )
        for point in results:
            filename = point.payload.get("filename", "")
            content_hash = point.payload.get("content_hash", "")
            if filename:
                file_hashes[filename] = content_hash
        if next_offset is None:
            break
        offset = next_offset
    return file_hashes


async def _delete_file_chunks(qdrant, collection_name, filename):
    """Delete all chunks belonging to a specific source file."""
    await qdrant.delete(
        collection_name=collection_name,
        points_selector=Filter(
            must=[FieldCondition(key="filename", match=MatchValue(value=filename))]
        ),
    )


async def main():
    parser = argparse.ArgumentParser(description="Ingest documents into Qdrant")
    parser.add_argument(
        "--rebuild", action="store_true",
        help="Drop and recreate the collection (full re-ingest)",
    )
    parser.add_argument(
        "--domains", type=str, default=None,
        help="Comma-separated domain filter (e.g. 'dsa' or 'dsa,databases')",
    )
    args = parser.parse_args()

    settings = get_settings()
    data_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "data", "kb")
    )

    domain_filter = None
    if args.domains:
        domain_filter = set(d.strip() for d in args.domains.split(","))
        print(f"Domain filter: {domain_filter}")

    print(f"Loading documents from {data_dir}")
    documents = load_documents(data_dir)
    if domain_filter:
        documents = [d for d in documents if d.metadata.get("domain") in domain_filter]
    if not documents:
        print("No documents found.")
        return

    print(f"Found {len(documents)} documents")
    print(f"Embedding model: {settings.EMBEDDING_MODEL}")
    embedding_service = EmbeddingService(
        settings.EMBEDDING_MODEL, query_prefix=settings.EMBEDDING_QUERY_PREFIX,
    )

    qdrant = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)

    if args.rebuild:
        print(f"--rebuild: dropping collection '{settings.QDRANT_COLLECTION}'...")
        existing = await qdrant.get_collections()
        if settings.QDRANT_COLLECTION in [c.name for c in existing.collections]:
            await qdrant.delete_collection(settings.QDRANT_COLLECTION)

    await ensure_collection(
        qdrant, settings.QDRANT_COLLECTION, embedding_service.dimension,
    )

    disk_files: dict[str, str] = {}
    doc_by_path: dict[str, object] = {}
    for doc in documents:
        rel = doc.metadata["filename"]
        disk_files[rel] = _content_hash(doc.content)
        doc_by_path[rel] = doc

    kb_version = _compute_kb_version(disk_files)
    print(f"KB version: {kb_version}")

    existing_hashes: dict[str, str] = {}
    if not args.rebuild:
        existing_hashes = await _get_existing_file_hashes(
            qdrant, settings.QDRANT_COLLECTION,
        )

    added = []
    updated = []
    unchanged = []
    removed = []

    for rel, new_hash in disk_files.items():
        old_hash = existing_hashes.get(rel)
        if old_hash is None:
            added.append(rel)
        elif old_hash != new_hash:
            updated.append(rel)
        else:
            unchanged.append(rel)

    disk_set = set(disk_files.keys())
    for filename in existing_hashes:
        if filename not in disk_set:
            removed.append(filename)

    print(f"\n  Added:     {len(added)} files")
    print(f"  Updated:   {len(updated)} files")
    print(f"  Unchanged: {len(unchanged)} files")
    print(f"  Removed:   {len(removed)} files\n")

    if not added and not updated and not removed:
        print("Nothing to do — all files up to date.")
        await qdrant.close()
        return

    start_time = time.time()
    total_chunks = 0

    for filename in removed:
        print(f"  Removing: {filename}")
        await _delete_file_chunks(qdrant, settings.QDRANT_COLLECTION, filename)

    for filename in updated:
        await _delete_file_chunks(qdrant, settings.QDRANT_COLLECTION, filename)

    to_ingest = added + updated

    all_chunks = []
    chunk_file_map = []
    for rel in to_ingest:
        doc = doc_by_path[rel]
        chunks = chunk_document(
            doc.content,
            doc.metadata,
            chunk_size=settings.CHUNK_SIZE,
            chunk_overlap=settings.CHUNK_OVERLAP,
        )
        all_chunks.extend(chunks)
        chunk_file_map.extend([(rel, c) for c in chunks])

    if all_chunks:
        print(f"  Embedding {len(all_chunks)} chunks in batch...")
        all_texts = [c.text for c in all_chunks]
        all_vectors = embedding_service.embed(all_texts)

        points = []
        for (rel, chunk), vector in zip(chunk_file_map, all_vectors):
            file_hash = disk_files[rel]
            points.append(PointStruct(
                id=_chunk_id(rel, chunk.metadata["chunk_index"]),
                vector=vector,
                payload={
                    "text": chunk.text,
                    **chunk.metadata,
                    "content_hash": file_hash,
                    "embedding_model": settings.EMBEDDING_MODEL,
                },
            ))

        BATCH_SIZE = 100
        for batch_start in range(0, len(points), BATCH_SIZE):
            batch = points[batch_start:batch_start + BATCH_SIZE]
            await qdrant.upsert(
                collection_name=settings.QDRANT_COLLECTION, points=batch,
            )

        total_chunks = len(points)
        file_counts: dict[str, int] = {}
        for rel, _ in chunk_file_map:
            file_counts[rel] = file_counts.get(rel, 0) + 1
        for i, rel in enumerate(to_ingest, 1):
            print(f"  [{i}/{len(to_ingest)}] {rel} — {file_counts[rel]} chunks")

    elapsed = time.time() - start_time
    print(
        f"\nDone: {len(added)} added, {len(updated)} updated, "
        f"{len(removed)} removed, {len(unchanged)} unchanged "
        f"({total_chunks} chunks ingested in {elapsed:.1f}s)"
    )
    await qdrant.close()

    await _notify_server()


async def _notify_server(base_url: str = "http://localhost:8000"):
    """Try to tell the running server to rebuild BM25 and clear stale cache."""
    import httpx

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(f"{base_url}/api/admin/rebuild-bm25")
            if r.status_code == 200:
                data = r.json()
                print(f"  Server: BM25 index rebuilt ({data.get('doc_count', '?')} docs)")
            else:
                print(f"  Server: BM25 rebuild returned {r.status_code}")

            r = await client.delete(f"{base_url}/api/cache")
            if r.status_code == 200:
                data = r.json()
                print(f"  Server: response cache cleared ({data.get('deleted', 0)} entries)")
            else:
                print(f"  Server: cache clear returned {r.status_code}")
    except httpx.ConnectError:
        print("  Server not running — remember to rebuild BM25 and clear cache:")
        print("    POST /api/admin/rebuild-bm25")
        print("    DELETE /api/cache")
    except Exception as e:
        print(f"  Server notification failed: {e}")


if __name__ == "__main__":
    asyncio.run(main())
