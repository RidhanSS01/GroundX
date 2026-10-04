import asyncio
import json
import time

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core.config import get_settings
from app.services.cache import find_cached_response, store_response
from app.services.llm import generate_answer, stream_answer
from app.services.pacer import pace_cached_text, pace_tokens
from app.services.retrieval import retrieve

router = APIRouter(prefix="/api")


class ChatRequest(BaseModel):
    query: str


def _format_sources(chunks):
    return [
        {
            "text": c.text,
            "source_file": c.source_file,
            "chunk_index": c.chunk_index,
            "similarity_score": c.similarity_score,
        }
        for c in chunks
    ]


@router.post("/chat")
async def chat(request: Request, body: ChatRequest):
    settings = get_settings()
    embedding_service = request.app.state.embedding_service
    qdrant_client = request.app.state.qdrant
    db = request.app.state.mongodb

    query_embedding = embedding_service.embed_single(body.query)

    cached = await find_cached_response(db, query_embedding, settings.CACHE_SIMILARITY_THRESHOLD)
    if cached:
        return {
            "answer": cached["response_text"],
            "sources": cached["sources"],
            "model_used": cached["model_used"],
            "tokens_used": cached["tokens_used"],
            "retrieval_time_ms": 0,
            "generation_time_ms": 0,
            "cached": True,
        }

    t0 = time.perf_counter()
    try:
        chunks, no_relevant_docs = await retrieve(
            query=body.query,
            embedding_service=embedding_service,
            qdrant_client=qdrant_client,
            collection_name=settings.QDRANT_COLLECTION,
            top_k=settings.TOP_K,
            relevance_threshold=settings.RELEVANCE_THRESHOLD,
        )
    except Exception:
        raise HTTPException(status_code=503, detail="Qdrant is unreachable")
    retrieval_ms = round((time.perf_counter() - t0) * 1000)

    if no_relevant_docs:
        return {
            "answer": "I don't have enough information to answer this question.",
            "sources": [],
            "model_used": settings.LLM_MODEL,
            "tokens_used": {"input": 0, "output": 0},
            "retrieval_time_ms": retrieval_ms,
            "generation_time_ms": 0,
        }

    t1 = time.perf_counter()
    try:
        llm_response = await generate_answer(
            query=body.query,
            chunks=chunks,
            base_url=settings.LLM_BASE_URL,
            model=settings.LLM_MODEL,
            api_key=settings.LLM_API_KEY,
        )
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"LLM service error: {e}")
    generation_ms = round((time.perf_counter() - t1) * 1000)

    sources = _format_sources(chunks)

    asyncio.create_task(store_response(
        db=db,
        query_text=body.query,
        query_embedding=query_embedding,
        response_text=llm_response.answer,
        sources=sources,
        model_used=llm_response.model,
        tokens_used=llm_response.tokens_used,
    ))

    return {
        "answer": llm_response.answer,
        "sources": sources,
        "model_used": llm_response.model,
        "tokens_used": llm_response.tokens_used,
        "retrieval_time_ms": retrieval_ms,
        "generation_time_ms": generation_ms,
    }


@router.get("/chat/stream")
async def chat_stream(request: Request, query: str = Query(...)):
    settings = get_settings()
    embedding_service = request.app.state.embedding_service
    qdrant_client = request.app.state.qdrant
    db = request.app.state.mongodb

    query_embedding = embedding_service.embed_single(query)

    cached = await find_cached_response(db, query_embedding, settings.CACHE_SIMILARITY_THRESHOLD)
    if cached:
        async def stream_cached():
            async for chunk in pace_cached_text(cached["response_text"]):
                event = json.dumps({"token": chunk, "done": False})
                yield f"data: {event}\n\n"
            final = json.dumps({
                "token": "",
                "done": True,
                "sources": cached["sources"],
                "metrics": {
                    "model_used": cached["model_used"],
                    "tokens_used": cached["tokens_used"],
                    "retrieval_time_ms": 0,
                    "generation_time_ms": 0,
                    "cached": True,
                },
            })
            yield f"data: {final}\n\n"

        return StreamingResponse(stream_cached(), media_type="text/event-stream")

    t0 = time.perf_counter()
    try:
        chunks, no_relevant_docs = await retrieve(
            query=query,
            embedding_service=embedding_service,
            qdrant_client=qdrant_client,
            collection_name=settings.QDRANT_COLLECTION,
            top_k=settings.TOP_K,
            relevance_threshold=settings.RELEVANCE_THRESHOLD,
        )
    except Exception:
        raise HTTPException(status_code=503, detail="Qdrant is unreachable")
    retrieval_ms = round((time.perf_counter() - t0) * 1000)

    if no_relevant_docs:
        async def stream_no_docs():
            msg = "I don't have enough information to answer this question."
            event = json.dumps({"token": msg, "done": False})
            yield f"data: {event}\n\n"
            final = json.dumps({
                "token": "",
                "done": True,
                "sources": [],
                "metrics": {
                    "model_used": settings.LLM_MODEL,
                    "tokens_used": {"input": 0, "output": 0},
                    "retrieval_time_ms": retrieval_ms,
                    "generation_time_ms": 0,
                },
            })
            yield f"data: {final}\n\n"

        return StreamingResponse(stream_no_docs(), media_type="text/event-stream")

    sources = _format_sources(chunks)

    async def stream_live():
        t1 = time.perf_counter()
        full_answer = []

        raw_stream = stream_answer(
            query=query,
            chunks=chunks,
            base_url=settings.LLM_BASE_URL,
            model=settings.LLM_MODEL,
            api_key=settings.LLM_API_KEY,
        )

        async for chunk in pace_tokens(raw_stream):
            full_answer.append(chunk)
            event = json.dumps({"token": chunk, "done": False})
            yield f"data: {event}\n\n"

        generation_ms = round((time.perf_counter() - t1) * 1000)
        answer_text = "".join(full_answer)

        asyncio.create_task(store_response(
            db=db,
            query_text=query,
            query_embedding=query_embedding,
            response_text=answer_text,
            sources=sources,
            model_used=settings.LLM_MODEL,
            tokens_used={"input": 0, "output": 0},
        ))

        final = json.dumps({
            "token": "",
            "done": True,
            "sources": sources,
            "metrics": {
                "model_used": settings.LLM_MODEL,
                "tokens_used": {"input": 0, "output": 0},
                "retrieval_time_ms": retrieval_ms,
                "generation_time_ms": generation_ms,
                "cached": False,
            },
        })
        yield f"data: {final}\n\n"

    return StreamingResponse(stream_live(), media_type="text/event-stream")
