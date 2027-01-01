"""Conversations and messages (MongoDB). Ownership is by user_id or, for guests, guest_id."""
import base64
import binascii
import re
from datetime import datetime, timedelta, timezone

from app.auth import repo

CONVERSATIONS = "conversations"
MESSAGES = "messages"
TITLE_MAX = 60
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

PUBLIC_FIELDS = ("id", "title", "domains", "created_at", "updated_at", "archived", "message_count")


def make_title(question: str, limit: int = TITLE_MAX) -> str:
    """First question, truncated to `limit` characters at a word boundary (no LLM call)."""
    text = re.sub(r"\s+", " ", question).strip()
    if len(text) <= limit:
        return text or "New chat"
    cut = text[:limit]
    if text[limit] != " " and " " in cut:
        cut = cut[: cut.rindex(" ")]
    return cut.rstrip(" ,;:-") or text[:limit]


def owner_filter(identity) -> dict:
    return {"user_id": identity.user_id} if identity.kind == "user" else {"guest_id": identity.guest_id}


def owns(identity, doc: dict) -> bool:
    if identity.kind == "user":
        return bool(identity.user_id) and doc.get("user_id") == identity.user_id
    return bool(identity.guest_id) and doc.get("guest_id") == identity.guest_id


def as_utc(value):
    """Mongo returns naive UTC datetimes; without an offset a browser reads them as local time."""
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def public_conversation(doc: dict) -> dict:
    return {
        "id": doc["_id"], "title": doc["title"], "domains": doc.get("domains"),
        "created_at": as_utc(doc["created_at"]), "updated_at": as_utc(doc["updated_at"]),
        "archived": bool(doc.get("archived")), "message_count": doc.get("message_count", 0),
    }


def public_message(doc: dict) -> dict:
    out = {k: v for k, v in doc.items() if k not in ("_id", "conversation_id", "seq")} | {"id": doc["_id"]}
    out["created_at"] = as_utc(out.get("created_at"))
    return out


async def ensure_indexes(db) -> None:
    await db[CONVERSATIONS].create_index([("user_id", 1), ("updated_at", -1)])
    await db[CONVERSATIONS].create_index([("guest_id", 1), ("updated_at", -1)])
    await db[MESSAGES].create_index([("conversation_id", 1), ("created_at", 1)])


async def create_conversation(db, identity, first_question: str, domains: list[str] | None, now: float) -> dict:
    ts = repo.to_dt(now)
    doc = {
        "_id": repo.new_id(),
        "user_id": identity.user_id, "guest_id": None if identity.kind == "user" else identity.guest_id,
        "title": make_title(first_question), "domains": domains,
        "created_at": ts, "updated_at": ts, "archived": False, "message_count": 0,
    }
    await db[CONVERSATIONS].insert_one(doc)
    return doc


async def get_owned(db, identity, conversation_id: str) -> dict | None:
    doc = await db[CONVERSATIONS].find_one({"_id": conversation_id})
    return doc if doc and owns(identity, doc) else None


async def add_message(db, conversation: dict, role: str, content: str, now: float, **fields) -> dict:
    """Append a message and bump the conversation. `seq` keeps order stable when two messages share a timestamp."""
    seq = conversation.get("message_count", 0)
    doc = {
        "_id": repo.new_id(), "conversation_id": conversation["_id"], "seq": seq, "role": role,
        "content": content, "rewritten_query": None, "query_id": None, "sources": [], "route": None,
        "partial": False, "created_at": repo.to_dt(now),
    }
    doc.update(fields)
    await db[MESSAGES].insert_one(doc)
    conversation["message_count"] = seq + 1
    await db[CONVERSATIONS].update_one(
        {"_id": conversation["_id"]},
        {"$set": {"message_count": seq + 1, "updated_at": repo.to_dt(now)}},
    )
    return doc


async def list_messages(db, conversation_id: str) -> list[dict]:
    docs = await db[MESSAGES].find({"conversation_id": conversation_id}).to_list(length=None)
    return sorted(docs, key=lambda d: (d.get("seq", 0), repo.as_ts(d["created_at"])))


async def recent_exchanges(db, conversation_id: str, limit: int) -> list[tuple[str, str]]:
    """Last `limit` (question, answer) pairs, oldest first. Interrupted answers are skipped."""
    messages = await list_messages(db, conversation_id)
    pairs, pending = [], None
    for m in messages:
        if m["role"] == "user":
            pending = m["content"]
        elif m["role"] == "assistant" and pending is not None:
            if not m.get("partial") and m["content"].strip():
                pairs.append((pending, m["content"]))
            pending = None
    return pairs[-limit:]


def encode_cursor(updated_at, doc_id: str) -> str:
    dt = updated_at if updated_at.tzinfo else updated_at.replace(tzinfo=timezone.utc)
    micros = (dt - EPOCH) // timedelta(microseconds=1)
    return base64.urlsafe_b64encode(f"{micros}|{doc_id}".encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        micros, doc_id = raw.split("|", 1)
        return EPOCH + timedelta(microseconds=int(micros)), doc_id
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise ValueError("invalid cursor") from exc


async def list_conversations(db, identity, cursor: str | None, limit: int, archived: bool = False):
    query = {**owner_filter(identity), "archived": archived}
    if archived is False:
        query["archived"] = {"$ne": True}
    if cursor:
        ts, doc_id = decode_cursor(cursor)
        query["$and"] = [{"$or": [
            {"updated_at": {"$lt": ts}},
            {"updated_at": ts, "_id": {"$lt": doc_id}},
        ]}]
    docs = await db[CONVERSATIONS].find(query).sort([("updated_at", -1), ("_id", -1)]).limit(limit + 1).to_list(length=limit + 1)
    page = docs[:limit]
    next_cursor = encode_cursor(page[-1]["updated_at"], page[-1]["_id"]) if len(docs) > limit else None
    return page, next_cursor


async def delete_conversation(db, conversation_id: str) -> None:
    """Deletes the conversation and its messages. Query logs stay: they are evaluation data."""
    await db[MESSAGES].delete_many({"conversation_id": conversation_id})
    await db[CONVERSATIONS].delete_one({"_id": conversation_id})


async def delete_all_for_user(db, user_id: str) -> None:
    ids = [d["_id"] for d in await db[CONVERSATIONS].find({"user_id": user_id}).to_list(length=None)]
    if ids:
        await db[MESSAGES].delete_many({"conversation_id": {"$in": ids}})
    await db[CONVERSATIONS].delete_many({"user_id": user_id})
