#!/usr/bin/env python3
"""Seed and clean up the throwaway stack used by the Playwright end-to-end tests.

`seed` creates an admin and several verified users in the database named by MONGODB_DB_NAME (the
e2e runner points it at a fresh throwaway database) and prints their credentials as JSON.
`cleanup` drops that database, the throwaway Qdrant collections and the throwaway Redis database.

Refuses to run unless the database name starts with "gx_e2e_", so it can never touch real data.

Usage (the runner sets the environment):
    python scripts/e2e_support.py seed --students 8
    python scripts/e2e_support.py cleanup
"""
import argparse
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import motor.motor_asyncio  # noqa: E402
import redis.asyncio as aioredis  # noqa: E402
from qdrant_client import AsyncQdrantClient  # noqa: E402

from app.auth import passwords, repo  # noqa: E402
from app.core.config import get_settings  # noqa: E402

PASSWORD = "e2e-password-123"


def _guard(settings) -> None:
    if not settings.MONGODB_DB_NAME.startswith("gx_e2e_"):
        sys.exit(f"Refusing to run: MONGODB_DB_NAME={settings.MONGODB_DB_NAME!r} does not start with 'gx_e2e_'.")


async def seed(students: int) -> dict:
    settings = get_settings()
    _guard(settings)
    client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGODB_URI)
    db = client[settings.MONGODB_DB_NAME]
    await repo.ensure_indexes(db)
    password_hash = passwords.hash_password(PASSWORD)
    now = __import__("time").time()
    admin = await repo.create_user(db, email="admin@e2e.test", password_hash=password_hash, display_name="Admin E2E", now=now, email_verified=True)
    await db[repo.USERS].update_one({"_id": admin["_id"]}, {"$set": {"role": "admin", "plan": "admin"}})
    users = []
    for i in range(1, students + 1):
        u = await repo.create_user(db, email=f"student{i}@e2e.test", password_hash=password_hash, display_name=f"Student {i}", now=now, email_verified=True)
        users.append({"email": u["email"], "id": u["_id"]})
    client.close()
    return {"password": PASSWORD, "admin": {"email": "admin@e2e.test", "id": admin["_id"]}, "students": users}


async def cleanup() -> None:
    settings = get_settings()
    _guard(settings)
    client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGODB_URI)
    await client.drop_database(settings.MONGODB_DB_NAME)
    client.close()
    if not settings.REDIS_URL.rstrip("/").split("/")[-1].isdigit() or settings.REDIS_URL.endswith("/0"):
        print("Not flushing Redis: REDIS_URL must name a non-default database (e.g. /5)")
    else:
        redis = aioredis.from_url(settings.REDIS_URL)
        await redis.flushdb()
        await redis.aclose()
    qdrant = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
    existing = {c.name for c in (await qdrant.get_collections()).collections}
    for name in (settings.QDRANT_COLLECTION, settings.ANCHOR_COLLECTION):
        if name in existing and name.startswith("e2e_"):         # only ever the throwaway collections
            await qdrant.delete_collection(name)
    await qdrant.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed")
    s.add_argument("--students", type=int, default=8)
    sub.add_parser("cleanup")
    args = parser.parse_args()
    if args.cmd == "seed":
        print(json.dumps(asyncio.run(seed(args.students))))
    else:
        asyncio.run(cleanup())


if __name__ == "__main__":
    main()
