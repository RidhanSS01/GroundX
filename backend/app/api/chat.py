import asyncio
import json
import time

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core.config import get_settings
from app.services.cache import find_cached_response, store_response
from app.services.gateway import gateway_complete, gateway_stream, GatewayError
from app.services.pacer import pace_cached_text, pace_tokens
from app.services.retrieval_pipeline import retrieval_pipeline

router = APIRouter(prefix="/api")

SYSTEM_PROMPT = (
    "You are a helpful assistant that answers questions about computer science "
    "and software engineering topics. Answer using ONLY the provided context "
    "documents. If the context doesn't contain enough information to answer, "
    "say 'I don't have enough information to answer this question.' Always "
    "cite which document your answer comes from. If any source is marked as "
    "unreviewed, note that the content has not been peer-reviewed."
)


class ChatRequest(BaseModel):
    query: str
    domains: list[str] | None = None


def _format_sources(chunks):
    return [
        {
            "text": c.text,
            "source_file": c.source_file,
            "chunk_index": c.chunk_index,
            "similarity_score": c.similarity_score,
            "domain": c.domain,
            "reviewed": c.reviewed,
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


def _retrieval_metadata(result):
    meta = {
        "layer": result.layer,
        "hyde_triggered": result.hyde_triggered,
        "chunks_used": result.chunks_used,
        "retrieval_time_ms": result.retrieval_time_ms,
    }
    if result.reranked:
        meta["reranked"] = True
        meta["rerank_top_score"] = result.rerank_top_score
    if result.intent_result:
        meta["matched_pattern"] = result.intent_result.matched_pattern
        meta["confidence"] = result.intent_result.confidence
        meta["topic"] = result.intent_result.topic
    if result.anchor_result:
        meta["matched_question"] = result.anchor_result.matched_question
        meta["similarity"] = result.anchor_result.similarity
        meta["topic"] = result.anchor_result.topic
    if result.chunks:
        domains = {c.domain for c in result.chunks if c.domain}
        if domains:
            meta["detected_domains"] = sorted(domains)
    return meta


def _validate_domains(domains: list[str] | None, ambiguity_config) -> None:
    if not domains or not ambiguity_config:
        return
    known = set(ambiguity_config.disambiguators.keys())
    for d in domains:
        if d not in known:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown domain: '{d}'. Known domains: {sorted(known)}",
            )


@router.post("/chat")
async def chat(request: Request, body: ChatRequest):
    settings = get_settings()
    embedding_service = request.app.state.embedding_service
    qdrant_client = request.app.state.qdrant
    db = request.app.state.mongodb
    registry = request.app.state.registry
    intent_matcher = request.app.state.intent_matcher
    anchor_matcher = request.app.state.anchor_matcher
    reranker = getattr(request.app.state, "reranker", None)
    bm25_index = getattr(request.app.state, "bm25_index", None)
    gw_router = getattr(request.app.state, "router", None)
    ewma = getattr(request.app.state, "ewma_tracker", None)
    ambiguous_terms = getattr(request.app.state, "ambiguity_config", None)

    _validate_domains(body.domains, ambiguous_terms)

    query_embedding = embedding_service.embed_query(body.query)

    cached = await find_cached_response(
        db, query_embedding, settings.CACHE_SIMILARITY_THRESHOLD,
        embedding_model=settings.EMBEDDING_MODEL,
    )
    if cached:
        return {
            "answer": cached["response_text"],
            "sources": cached["sources"],
            "retrieval": {"layer": "cache", "retrieval_time_ms": 0},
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

    try:
        pipeline_result = await retrieval_pipeline(
            query=body.query,
            embedding_service=embedding_service,
            qdrant_client=qdrant_client,
            intent_matcher=intent_matcher,
            anchor_matcher=anchor_matcher,
            collection_name=settings.QDRANT_COLLECTION,
            registry=registry,
            db=db,
            top_k=settings.TOP_K,
            relevance_threshold=settings.RELEVANCE_THRESHOLD,
            hyde_threshold=settings.HYDE_TRIGGER_THRESHOLD,
            mmr_lambda=settings.MMR_LAMBDA,
            rrf_k=settings.RRF_K,
            reranker=reranker,
            rerank_candidates=settings.RERANK_CANDIDATES,
            bm25_index=bm25_index,
            domains=body.domains,
            ambiguous_terms=ambiguous_terms,
        )
    except Exception:
        raise HTTPException(status_code=503, detail="Retrieval failed")

    retrieval_meta = _retrieval_metadata(pipeline_result)

    if pipeline_result.layer in ("intent", "anchor"):
        return {
            "answer": pipeline_result.answer,
            "sources": [],
            "retrieval": retrieval_meta,
            "gateway": {
                "query_type": pipeline_result.layer,
                "model_used": None,
                "provider": None,
                "was_fallback": False,
                "cost": 0.0,
                "latency_ms": 0,
            },
        }

    if not pipeline_result.chunks:
        return {
            "answer": "I don't have enough information to answer this question.",
            "sources": [],
            "retrieval": retrieval_meta,
            "gateway": {
                "query_type": "full_search",
                "model_used": None,
                "provider": None,
                "was_fallback": False,
                "cost": 0.0,
                "latency_ms": 0,
            },
        }

    messages = _build_messages(body.query, pipeline_result.chunks)
    sources = _format_sources(pipeline_result.chunks)

    try:
        llm_response, classification = await gateway_complete(
            messages=messages,
            registry=registry,
            db=db,
            query_text=body.query,
            router=gw_router,
            ewma=ewma,
            deadline_s=settings.GATEWAY_DEADLINE_S,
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
        embedding_model=settings.EMBEDDING_MODEL,
    ))

    return {
        "answer": llm_response.text,
        "sources": sources,
        "retrieval": retrieval_meta,
        "gateway": {
            "query_type": classification.query_type,
            "final_model": llm_response.model,
            "provider": llm_response.provider,
            "was_fallback": False,
            "cost": llm_response.cost,
            "latency_ms": llm_response.latency_ms,
            "ttft_ms": llm_response.ttft_ms,
        },
    }


@router.get("/chat/stream")
async def chat_stream(
    request: Request,
    query: str = Query(...),
    domains: str | None = Query(None, description="Comma-separated domain IDs"),
):
    settings = get_settings()
    embedding_service = request.app.state.embedding_service
    qdrant_client = request.app.state.qdrant
    db = request.app.state.mongodb
    registry = request.app.state.registry
    intent_matcher = request.app.state.intent_matcher
    anchor_matcher = request.app.state.anchor_matcher
    reranker = getattr(request.app.state, "reranker", None)
    bm25_index = getattr(request.app.state, "bm25_index", None)
    gw_router = getattr(request.app.state, "router", None)
    ewma = getattr(request.app.state, "ewma_tracker", None)
    ambiguous_terms = getattr(request.app.state, "ambiguity_config", None)

    domain_list = [d.strip() for d in domains.split(",") if d.strip()] if domains else None

    query_embedding = embedding_service.embed_query(query)

    cached = await find_cached_response(
        db, query_embedding, settings.CACHE_SIMILARITY_THRESHOLD,
        embedding_model=settings.EMBEDDING_MODEL,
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
                "retrieval": {"layer": "cache", "retrieval_time_ms": 0},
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

    try:
        pipeline_result = await retrieval_pipeline(
            query=query,
            embedding_service=embedding_service,
            qdrant_client=qdrant_client,
            intent_matcher=intent_matcher,
            anchor_matcher=anchor_matcher,
            collection_name=settings.QDRANT_COLLECTION,
            registry=registry,
            db=db,
            top_k=settings.TOP_K,
            relevance_threshold=settings.RELEVANCE_THRESHOLD,
            hyde_threshold=settings.HYDE_TRIGGER_THRESHOLD,
            mmr_lambda=settings.MMR_LAMBDA,
            rrf_k=settings.RRF_K,
            reranker=reranker,
            rerank_candidates=settings.RERANK_CANDIDATES,
            bm25_index=bm25_index,
            domains=domain_list,
            ambiguous_terms=ambiguous_terms,
        )
    except Exception:
        raise HTTPException(status_code=503, detail="Retrieval failed")

    retrieval_meta = _retrieval_metadata(pipeline_result)

    if pipeline_result.layer in ("intent", "anchor"):
        async def stream_precomputed():
            answer = pipeline_result.answer
            async for chunk in pace_cached_text(answer):
                event = json.dumps({"token": chunk, "done": False})
                yield f"data: {event}\n\n"
            final = json.dumps({
                "token": "",
                "done": True,
                "sources": [],
                "retrieval": retrieval_meta,
                "gateway": {
                    "query_type": pipeline_result.layer,
                    "model_used": None,
                    "provider": None,
                    "was_fallback": False,
                    "cost": 0.0,
                    "latency_ms": 0,
                },
            })
            yield f"data: {final}\n\n"

        return StreamingResponse(
            stream_precomputed(), media_type="text/event-stream"
        )

    if not pipeline_result.chunks:
        async def stream_no_docs():
            msg = "I don't have enough information to answer this question."
            event = json.dumps({"token": msg, "done": False})
            yield f"data: {event}\n\n"
            final = json.dumps({
                "token": "",
                "done": True,
                "sources": [],
                "retrieval": retrieval_meta,
                "gateway": {
                    "query_type": "full_search",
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

    messages = _build_messages(query, pipeline_result.chunks)
    sources = _format_sources(pipeline_result.chunks)

    try:
        token_gen, classification, model_name, provider_name = (
            await gateway_stream(
                messages=messages,
                registry=registry,
                db=db,
                query_text=query,
                router=gw_router,
                ewma=ewma,
                deadline_s=settings.GATEWAY_DEADLINE_S,
            )
        )
    except GatewayError as e:
        raise HTTPException(status_code=503, detail=str(e))

    async def stream_live():
        t1 = time.perf_counter()
        full_answer = []
        stream_interrupted = False

        try:
            async for chunk in pace_tokens(token_gen):
                full_answer.append(chunk)
                event = json.dumps({"token": chunk, "done": False})
                yield f"data: {event}\n\n"
        except Exception:
            stream_interrupted = True
            final = json.dumps({
                "token": "",
                "done": True,
                "error": "generation interrupted",
                "partial": True,
                "sources": sources,
                "retrieval": retrieval_meta,
            })
            yield f"data: {final}\n\n"
            return

        generation_ms = round((time.perf_counter() - t1) * 1000)
        answer_text = "".join(full_answer)

        if not stream_interrupted and answer_text:
            asyncio.create_task(store_response(
                db=db,
                query_text=query,
                query_embedding=query_embedding,
                response_text=answer_text,
                sources=sources,
                model_used=model_name,
                tokens_used={"input": 0, "output": 0},
                embedding_model=settings.EMBEDDING_MODEL,
            ))

        final = json.dumps({
            "token": "",
            "done": True,
            "sources": sources,
            "retrieval": retrieval_meta,
            "gateway": {
                "query_type": classification.query_type,
                "final_model": model_name,
                "provider": provider_name,
                "was_fallback": False,
                "cost": 0.0,
                "latency_ms": generation_ms,
                "cached": False,
            },
        })
        yield f"data: {final}\n\n"

    return StreamingResponse(stream_live(), media_type="text/event-stream")
