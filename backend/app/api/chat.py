import asyncio
import json
import time

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core.config import get_settings
from app.services.cache import find_cached_response, store_response
from app.services.classifier import classify_query
from app.services.gateway import gateway_complete, gateway_stream, GatewayError
from app.services.pacer import pace_cached_text, pace_tokens
from app.services.retrieval import retrieve

router = APIRouter(prefix="/api")

SYSTEM_PROMPT = (
    "You are a helpful assistant that answers questions about data structures "
    "and algorithms. Answer using ONLY the provided context documents. If the "
    "context doesn't contain enough information to answer, say 'I don't have "
    "enough information to answer this question.' Always cite which document "
    "your answer comes from."
)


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


def _build_messages(query: str, chunks) -> list[dict]:
    parts = []
    for i, c in enumerate(chunks, 1):
        parts.append(f"[Document {i} — {c.source_file}]\n{c.text}")
    context = "\n\n".join(parts)
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {query}"},
    ]


@router.post("/chat")
async def chat(request: Request, body: ChatRequest):
    settings = get_settings()
    embedding_service = request.app.state.embedding_service
    qdrant_client = request.app.state.qdrant
    db = request.app.state.mongodb
    registry = request.app.state.registry

    query_embedding = embedding_service.embed_single(body.query)

    cached = await find_cached_response(
        db, query_embedding, settings.CACHE_SIMILARITY_THRESHOLD
    )
    if cached:
        return {
            "answer": cached["response_text"],
            "sources": cached["sources"],
            "gateway": {
                "query_type": "cached",
                "model_used": cached["model_used"],
                "provider": "cache",
                "was_fallback": False,
                "cost": 0.0,
                "latency_ms": 0,
            },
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
        classification = classify_query(body.query)
        return {
            "answer": "I don't have enough information to answer this question.",
            "sources": [],
            "gateway": {
                "query_type": classification.query_type,
                "model_used": None,
                "provider": None,
                "was_fallback": False,
                "cost": 0.0,
                "latency_ms": 0,
            },
        }

    messages = _build_messages(body.query, chunks)
    sources = _format_sources(chunks)

    try:
        llm_response, classification = await gateway_complete(
            messages=messages,
            registry=registry,
            db=db,
            query_text=body.query,
        )
    except GatewayError as e:
        raise HTTPException(status_code=503, detail=str(e))

    asyncio.create_task(store_response(
        db=db,
        query_text=body.query,
        query_embedding=query_embedding,
        response_text=llm_response.text,
        sources=sources,
        model_used=llm_response.model,
        tokens_used={
            "input": llm_response.input_tokens,
            "output": llm_response.output_tokens,
        },
    ))

    return {
        "answer": llm_response.text,
        "sources": sources,
        "gateway": {
            "query_type": classification.query_type,
            "model_used": llm_response.model,
            "provider": llm_response.provider,
            "was_fallback": False,
            "cost": llm_response.cost,
            "latency_ms": llm_response.latency_ms,
        },
    }


@router.get("/chat/stream")
async def chat_stream(request: Request, query: str = Query(...)):
    settings = get_settings()
    embedding_service = request.app.state.embedding_service
    qdrant_client = request.app.state.qdrant
    db = request.app.state.mongodb
    registry = request.app.state.registry

    query_embedding = embedding_service.embed_single(query)

    cached = await find_cached_response(
        db, query_embedding, settings.CACHE_SIMILARITY_THRESHOLD
    )
    if cached:
        async def stream_cached():
            async for chunk in pace_cached_text(cached["response_text"]):
                event = json.dumps({"token": chunk, "done": False})
                yield f"data: {event}\n\n"
            final = json.dumps({
                "token": "",
                "done": True,
                "sources": cached["sources"],
                "gateway": {
                    "query_type": "cached",
                    "model_used": cached["model_used"],
                    "provider": "cache",
                    "was_fallback": False,
                    "cost": 0.0,
                    "latency_ms": 0,
                    "cached": True,
                },
            })
            yield f"data: {final}\n\n"

        return StreamingResponse(
            stream_cached(), media_type="text/event-stream"
        )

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
        classification = classify_query(query)

        async def stream_no_docs():
            msg = "I don't have enough information to answer this question."
            event = json.dumps({"token": msg, "done": False})
            yield f"data: {event}\n\n"
            final = json.dumps({
                "token": "",
                "done": True,
                "sources": [],
                "gateway": {
                    "query_type": classification.query_type,
                    "model_used": None,
                    "provider": None,
                    "was_fallback": False,
                    "cost": 0.0,
                    "latency_ms": 0,
                },
            })
            yield f"data: {final}\n\n"

        return StreamingResponse(
            stream_no_docs(), media_type="text/event-stream"
        )

    messages = _build_messages(query, chunks)
    sources = _format_sources(chunks)

    try:
        token_gen, classification, model_name, provider_name = (
            await gateway_stream(
                messages=messages,
                registry=registry,
                db=db,
                query_text=query,
            )
        )
    except GatewayError as e:
        raise HTTPException(status_code=503, detail=str(e))

    async def stream_live():
        t1 = time.perf_counter()
        full_answer = []

        async for chunk in pace_tokens(token_gen):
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
            model_used=model_name,
            tokens_used={"input": 0, "output": 0},
        ))

        final = json.dumps({
            "token": "",
            "done": True,
            "sources": sources,
            "gateway": {
                "query_type": classification.query_type,
                "model_used": model_name,
                "provider": provider_name,
                "was_fallback": False,
                "cost": 0.0,
                "latency_ms": generation_ms,
                "cached": False,
            },
        })
        yield f"data: {final}\n\n"

    return StreamingResponse(stream_live(), media_type="text/event-stream")
