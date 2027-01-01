#!/usr/bin/env python3
"""Promote an existing user to admin (role=admin, plan=admin => unlimited).

The user must already exist: sign up through the app first, then run this.

Usage:
    cd backend && PYTHONPATH=. python ../scripts/create_admin.py --email you@example.com
"""
import argparse
import asyncio
import os
import sys

import motor.motor_asyncio

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.auth.repo import promote_to_admin
from app.core.config import get_settings


async def main() -> int:
    parser = argparse.ArgumentParser(description="Promote a user to admin")
    parser.add_argument("--email", required=True)
    args = parser.parse_args()

    settings = get_settings()
    client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGODB_URI)
    try:
        ok = await promote_to_admin(client[settings.MONGODB_DB_NAME], args.email)
    finally:
        client.close()
    if not ok:
        print(f"No user with email {args.email.strip().lower()}. Sign up first, then rerun.")
        return 1
    print(f"{args.email.strip().lower()} is now an admin (effective immediately: the role is read from the database).")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
