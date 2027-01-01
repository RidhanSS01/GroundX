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
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings
from app.services.embeddings import EmbeddingService
from app.services.kb_ingest import build_points, document_hash, upsert_points
from app.services.kb_version import compute_kb_version
from app.services.loader import load_documents
from app.services.vector_store import ensure_collection

from qdrant_client import AsyncQdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchValue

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
    parser.add_argument(
        "--no-notify", action="store_true",
        help="Do not tell a running server to rebuild BM25 and clear its cache (used for throwaway collections)",
    )
    args = parser.parse_args()

    settings = get_settings()
    data_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", settings.KB_DIR)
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
        disk_files[rel] = document_hash(doc)  # text + frontmatter, so a review flag change is noticed
        doc_by_path[rel] = doc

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

    if to_ingest:
        print(f"  Embedding chunks for {len(to_ingest)} files in batch...")
        points = build_points([doc_by_path[rel] for rel in to_ingest], embedding_service, settings)
        await upsert_points(qdrant, settings.QDRANT_COLLECTION, points)

        total_chunks = len(points)
        file_counts: dict[str, int] = {}
        for point in points:
            file_counts[point.payload["filename"]] = file_counts.get(point.payload["filename"], 0) + 1
        for i, rel in enumerate(to_ingest, 1):
            print(f"  [{i}/{len(to_ingest)}] {rel} — {file_counts.get(rel, 0)} chunks")

    kb_version = await compute_kb_version(qdrant, settings.QDRANT_COLLECTION)
    print(f"KB version: {kb_version}")

    elapsed = time.time() - start_time
    print(
        f"\nDone: {len(added)} added, {len(updated)} updated, "
        f"{len(removed)} removed, {len(unchanged)} unchanged "
        f"({total_chunks} chunks ingested in {elapsed:.1f}s)"
    )
    await qdrant.close()

    if not args.no_notify:
        await _notify_server()


async def _notify_server(base_url: str = "http://localhost:8000"):
    """Try to tell the running server to rebuild BM25 and clear stale cache (admin endpoints)."""
    import httpx

    sys.path.insert(0, os.path.dirname(__file__))
    from gx_client import MissingAdminCredentials, async_admin_client

    try:
        client = await async_admin_client(base_url)
    except MissingAdminCredentials as e:
        print(f"  Server not notified: {e}")
        print("  Restart the server or call POST /api/admin/rebuild-bm25 and DELETE /api/cache as an admin.")
        return
    except httpx.ConnectError:
        print("  Server not running — remember to rebuild BM25 and clear cache:")
        print("    POST /api/admin/rebuild-bm25")
        print("    DELETE /api/cache")
        return
    except Exception as e:
        print(f"  Server notification failed (admin sign-in): {type(e).__name__}")
        return

    try:
        async with client:
            r = await client.post("/api/admin/rebuild-bm25")
            if r.status_code == 200:
                data = r.json()
                print(f"  Server: BM25 index rebuilt ({data.get('doc_count', '?')} docs), kb_version={data.get('kb_version')}")
            else:
                print(f"  Server: BM25 rebuild returned {r.status_code}")

            r = await client.delete("/api/cache")
            if r.status_code == 200:
                data = r.json()
                print(f"  Server: response cache cleared ({data.get('deleted', 0)} entries)")
            else:
                print(f"  Server: cache clear returned {r.status_code}")
    except Exception as e:
        print(f"  Server notification failed: {e}")


if __name__ == "__main__":
    asyncio.run(main())
