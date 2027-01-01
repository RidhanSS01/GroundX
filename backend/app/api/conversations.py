"""Conversation list, detail, rename/archive and delete (ownership: someone else's is a 404)."""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_validator

from app.auth.deps import Identity, get_identity
from app.services import conversations as svc

router = APIRouter(prefix="/api/conversations")


class PatchBody(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=120)
    archived: bool | None = None

    @model_validator(mode="after")
    def _something(self):
        if self.title is None and self.archived is None:
            raise ValueError("send title and/or archived")
        if self.title is not None and not self.title.strip():
            raise ValueError("title cannot be blank")
        return self


async def _owned_or_404(request: Request, identity: Identity, conversation_id: str) -> dict:
    doc = await svc.get_owned(request.app.state.mongodb, identity, conversation_id)
    if doc is None:
        raise HTTPException(404, detail="conversation not found")
    return doc


@router.get("")
async def list_conversations(
    request: Request,
    cursor: str | None = Query(None),
    limit: int = Query(30, ge=1, le=100),
    archived: bool = Query(False),
    identity: Identity = Depends(get_identity),
):
    try:
        docs, next_cursor = await svc.list_conversations(request.app.state.mongodb, identity, cursor, limit, archived)
    except ValueError:
        raise HTTPException(422, detail="invalid cursor")
    return {"conversations": [svc.public_conversation(d) for d in docs], "next_cursor": next_cursor}


@router.get("/{conversation_id}")
async def get_conversation(conversation_id: str, request: Request, identity: Identity = Depends(get_identity)):
    conversation = await _owned_or_404(request, identity, conversation_id)
    messages = await svc.list_messages(request.app.state.mongodb, conversation_id)
    return {
        "conversation": svc.public_conversation(conversation),
        "messages": [svc.public_message(m) for m in messages],
    }


@router.patch("/{conversation_id}")
async def patch_conversation(
    conversation_id: str, body: PatchBody, request: Request, identity: Identity = Depends(get_identity),
):
    await _owned_or_404(request, identity, conversation_id)
    changes = {}
    if body.title is not None:
        changes["title"] = body.title.strip()
    if body.archived is not None:
        changes["archived"] = body.archived
    db = request.app.state.mongodb
    await db[svc.CONVERSATIONS].update_one({"_id": conversation_id}, {"$set": changes})
    return svc.public_conversation(await db[svc.CONVERSATIONS].find_one({"_id": conversation_id}))


@router.delete("/{conversation_id}")
async def delete_conversation(conversation_id: str, request: Request, identity: Identity = Depends(get_identity)):
    await _owned_or_404(request, identity, conversation_id)
    await svc.delete_conversation(request.app.state.mongodb, conversation_id)
    return {"ok": True}
