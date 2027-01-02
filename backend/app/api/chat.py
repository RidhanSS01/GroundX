import asyncio
import contextlib
import logging
import json
import time
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.api.kb import get_library
from app.auth.deps import Identity, attach_guest_cookie, get_identity
from app.core.config import get_settings
from app.services import conversations as conv
from app.services.cache import find_cached_response, store_response
from app.services.gateway import gateway_complete, gateway_stream, GatewayError
from app.services.pacer import pace_cached_text, pace_tokens
from app.services.query_log import generate_query_id, log_query
from app.ratelimit.edge import request_ip
from app.services.retrieval_pipeline import retrieval_pipeline
from app.services.section_expansion import expand_sections
from app.services.rewrite import (
    RewriteOutcome, format_history_for_answer, rewrite_question,
)

router = APIRouter(prefix="/api")

SYSTEM_PROMPT = (
    "You are a helpful study assistant for computer science and software engineering. "
    "Answer using ONLY the provided context documents. Each document has a header "
    "showing its source file, domain, heading path, and review status. "
    "If the same term appears in different domains (e.g. 'index' in DSA vs databases, "
    "'heap' in DSA vs operating systems), address the meaning relevant to the question "
    "and note if the term has a different meaning in another domain. "
    "If the context doesn't contain enough information, say "
    "'I don't have enough information to answer this question.' "
    "Always cite which document your answer comes from by its number, written only as [n] "
    "(for example [1] or [2][3]); never use any other citation mark. "
    "If any source is marked 'reviewed: no', note that the content has not been peer-reviewed."
)

NO_INFO_ANSWER = "I don't have enough information to answer this question."

# Added to the system prompt for spoken answers (style="voice"). The full markdown still goes to the
# screen; this only shapes how the model writes so that it also sounds right read aloud.
VOICE_ADDENDUM = (
    " This answer will be read aloud to the user as well as shown on screen. Keep it SHORT: at most {max_words} words "
    "(about {sentences} sentences), then stop, even if there is more to say; the user can ask a follow-up. "
    "Use plain spoken sentences: no lists, headings, tables or other markdown formatting. "
    "If code is needed, put it in one fenced code block and say once, in a sentence, that the code is on screen. "
    "Keep citing sources as [n] at the end of the sentence they support."
)

_background_tasks: set[asyncio.Task] = set()


def _spawn(coro) -> None:
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


class ChatRequest(BaseModel):
    query: str
    domains: list[str] | None = None


def _format_sources(chunks):
    return [
        {
            "text": c.text,
            "source_file": c.source_file,
            "chunk_index": c.chunk_index,
            "chunk_id": c.chunk_id,
            "heading_path": c.heading_path,
            "similarity_score": c.similarity_score,
            "domain": c.domain,
            "reviewed": c.reviewed,
            "via_xref": c.via_xref,
        }
        for c in chunks
    ]


def _build_messages(
    query: str, chunks, history_text: str = "", standalone: str | None = None,
    style: str = "text", max_words: int = 120,
) -> list[dict]:
    parts = []
    for i, c in enumerate(chunks, 1):
        reviewed_tag = "yes" if c.reviewed else "no"
        header = (
            f"[{i}] {c.source_file} | {c.domain or 'unknown'} | "
            f"{c.heading_path or '-'} | reviewed: {reviewed_tag}"
        )
        parts.append(f"{header}\n{c.text}")
    context = "\n\n".join(parts)
    history = ""
    if history_text:
        history = (
            "Conversation so far (use it ONLY to resolve references such as 'it' or 'that'; "
            "every fact in your answer must come from the context documents below, never from this history):\n"
            f"{history_text}\n\n"
        )
    question = f"Question: {query}"
    if standalone:
        question += f"\nThe same question made standalone: {standalone}"
    system = SYSTEM_PROMPT + (VOICE_ADDENDUM.format(max_words=max_words, sentences=max(2, max_words // 25)) if style == "voice" else "")
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"{history}Context:\n{context}\n\n{question}"},
    ]


def _retrieval_metadata(result):
    refused = result.layer == "full_search" and not result.chunks
    meta = {
        "layer": result.layer,
        "hyde_triggered": result.hyde_triggered,
        "chunks_used": result.chunks_used,
        "retrieval_time_ms": result.retrieval_time_ms,
        "refused": refused,
        "cache_hit": False,
        "anchor_best_similarity": result.anchor_best_similarity,
        "candidates": result.candidates,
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
        domain_scores: dict[str, float] = {}
        total_score = 0.0
        for c in result.chunks:
            d = c.domain or "unknown"
            domain_scores[d] = domain_scores.get(d, 0.0) + c.similarity_score
            total_score += c.similarity_score
        if total_score > 0:
            meta["detected_domains"] = {
                d: round(s / total_score, 3) for d, s in sorted(domain_scores.items())
            }
        else:
            meta["detected_domains"] = {d: 0.0 for d in sorted(domain_scores)}
    return meta


def _cache_retrieval_metadata() -> dict:
    return {
        "layer": "cache",
        "retrieval_time_ms": 0,
        "hyde_triggered": False,
        "refused": False,
        "cache_hit": True,
    }


def _gateway_meta(
    *,
    query_type: str,
    model: str | None = None,
    provider: str | None = None,
    trace: dict | None = None,
    cost: float = 0.0,
    latency_ms: float = 0,
    ttft_ms: float | None = None,
    total_ms: float = 0,
    tokens: dict | None = None,
    cached: bool = False,
) -> dict:
    trace = trace or {}
    return {
        "query_type": query_type,
        "final_model": model,
        "provider": provider,
        "was_fallback": bool(trace.get("was_fallback", False)),
        "attempted": [
            {"model": a.get("model"), "provider": a.get("provider"), "outcome": a.get("outcome")}
            for a in trace.get("attempts", [])
        ],
        "skipped": [
            {"model": s.get("model"), "reason": s.get("reason")}
            for s in trace.get("skipped", [])
        ],
        "cost": cost,
        "latency_ms": latency_ms,
        "ttft_ms": ttft_ms,
        "total_ms": total_ms,
        "tokens": tokens or {"input": 0, "output": 0, "reasoning": 0, "estimated": False},
        "cached": cached,
    }


def _elapsed_ms(t0: float) -> int:
    return round((time.perf_counter() - t0) * 1000)


def _normalize_domains(domains: list[str] | None) -> list[str] | None:
    cleaned = sorted({d.strip() for d in (domains or []) if d and d.strip()})
    return cleaned or None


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


class ChatContext:
    """Who is asking, the rate-limit admission, and the conversation turn this request belongs to."""

    def __init__(self, request: Request, identity: Identity, query_id: str):
        self.request = request
        self.identity = identity
        self.query_id = query_id
        self.limiter = getattr(request.app.state, "limiter", None)
        self.admission = None
        self.conversation: dict | None = None
        self.original_query = ""
        self.rewrite: RewriteOutcome | None = None
        self.domains: list[str] | None = None
        self.extra_log: dict = {}                  # merged into the query-log row (the voice channel adds "channel")
        self.logged = asyncio.Event()              # set once this turn's query-log row has been written
        self.assistant_saved = False

    async def admit(self) -> None:
        if self.limiter is None:
            return
        guest_ip = request_ip(self.request) if self.identity.kind == "guest" else None
        self.admission = await self.limiter.admit(self.identity, self.query_id, guest_ip=guest_ip)

    # -- conversation ----------------------------------------------------------------
    async def load_conversation(self, conversation_id: str) -> None:
        doc = await conv.get_owned(self.request.app.state.mongodb, self.identity, conversation_id)
        if doc is None:
            raise HTTPException(404, detail="conversation not found")
        self.conversation = doc

    async def begin_turn(self, effective_query: str) -> None:
        """Create the conversation if needed and store the user's message, before generation."""
        db = self.request.app.state.mongodb
        now = self.request.app.state.clock()
        if self.conversation is None:
            self.conversation = await conv.create_conversation(
                db, self.identity, self.original_query, self.domains, now,
            )
        rewritten = effective_query if self.rewrite and self.rewrite.rewritten else None
        await conv.add_message(
            db, self.conversation, "user", self.original_query, now,
            rewritten_query=rewritten, query_id=self.query_id,
        )

    @property
    def rewritten_query(self) -> str | None:
        return self.rewrite.query if self.rewrite and self.rewrite.rewritten else None

    def meta_event(self) -> str:
        return _sse({
            "type": "meta",
            "conversation_id": self.conversation["_id"] if self.conversation else None,
            "query_id": self.query_id,
            "rewritten_query": self.rewritten_query,
        })

    def message_route(self, retrieval: dict, gateway: dict) -> dict:
        return {
            "layer": retrieval.get("layer"),
            "model": gateway.get("final_model"),
            "ttft_ms": gateway.get("ttft_ms"),
            "cache_hit": bool(retrieval.get("cache_hit")),
            "hyde_triggered": bool(retrieval.get("hyde_triggered")),
            "refused": bool(retrieval.get("refused")),
            "retrieval": retrieval,
            "gateway": gateway,
        }

    async def save_assistant(self, answer: str, sources: list, retrieval: dict, gateway: dict, partial: bool = False) -> None:
        if self.conversation is None or self.assistant_saved:
            return
        self.assistant_saved = True
        try:
            await conv.add_message(
                self.request.app.state.mongodb, self.conversation, "assistant", answer,
                self.request.app.state.clock(), query_id=self.query_id, sources=sources,
                route=self.message_route(retrieval, gateway), partial=partial,
            )
        except Exception:
            logging.getLogger(__name__).warning("Failed to store assistant message", exc_info=True)

    async def mark_assistant_partial(self) -> None:
        """The model had already finished (so the full text is stored) but the person did not hear it all:
        flag the stored message as partial. Partial messages are also left out of follow-up context."""
        if self.conversation is None or not self.assistant_saved:
            return
        try:
            await self.request.app.state.mongodb[conv.MESSAGES].update_one(
                {"conversation_id": self.conversation["_id"], "query_id": self.query_id, "role": "assistant"},
                {"$set": {"partial": True}},
            )
        except Exception:
            logging.getLogger(__name__).warning("Failed to flag assistant message as partial", exc_info=True)

    # -- logging and limits -----------------------------------------------------------
    async def log_query(self, db, query_id, query, *args, **kwargs):
        extra = {
            "conversation_id": self.conversation["_id"] if self.conversation else None,
            "original_query": self.original_query or query,
            "rewritten_query": self.rewritten_query,
            "rewrite_skipped_reason": self.rewrite.skipped_reason if self.rewrite else None,
            **self.extra_log,
        }
        try:
            await log_query(
                db, query_id, query, *args, user_id=self.identity.user_id, guest_id=self.identity.guest_id,
                extra=extra, **kwargs,
            )
        finally:
            self.logged.set()

    async def charge(self, kind: str, hyde: bool = False) -> None:
        """Charge the rest of the cost once the answer layer is known (admission took 1)."""
        if self.limiter and self.admission:
            rewrite_called = bool(self.rewrite and self.rewrite.llm_called)
            await self.limiter.post_charge(self.admission, kind, hyde, rewrite_called)

    async def release(self) -> None:
        if self.limiter and self.admission:
            await self.limiter.release(self.admission)

    async def finish(self, kind: str, hyde: bool) -> None:
        await self.charge(kind, hyde)
        await self.release()

    def stream(self, generator, kind: str, hyde: bool = False) -> StreamingResponse:
        async def guarded():
            try:
                if self.conversation is not None:
                    yield self.meta_event()
                async for item in generator:
                    yield item
            finally:
                # Close the inner generator ourselves so its disconnect handling (store a partial
                # answer) runs now rather than whenever the garbage collector gets to it.
                with contextlib.suppress(BaseException):
                    await generator.aclose()
                # Runs on completion, error and client disconnect. Scheduled as a task so a
                # cancelled request cannot cancel its own cleanup.
                _spawn(self.finish(kind, hyde))

        response = StreamingResponse(guarded(), media_type="text/event-stream")
        attach_guest_cookie(response, self.request, self.identity)
        return response


async def _run_retrieval(request: Request, query: str, domains, settings, query_embedding=None):
    state = request.app.state
    try:
        result = await retrieval_pipeline(
            query=query,
            embedding_service=state.embedding_service,
            qdrant_client=state.qdrant,
            intent_matcher=state.intent_matcher,
            anchor_matcher=state.anchor_matcher,
            collection_name=settings.QDRANT_COLLECTION,
            registry=state.registry,
            db=state.mongodb,
            top_k=settings.TOP_K,
            relevance_threshold=settings.RELEVANCE_THRESHOLD,
            hyde_threshold=settings.HYDE_TRIGGER_THRESHOLD,
            mmr_lambda=settings.MMR_LAMBDA,
            rrf_k=settings.RRF_K,
            reranker=getattr(state, "reranker", None),
            rerank_candidates=settings.RERANK_CANDIDATES,
            bm25_index=getattr(state, "bm25_index", None),
            domains=domains,
            ambiguous_terms=getattr(state, "ambiguity_config", None),
            query_embedding=query_embedding,
            related_map=getattr(state, "related_map", None),
            xref_enabled=settings.XREF_ENABLED,
            xref_score_threshold=settings.XREF_SCORE_THRESHOLD,
            xref_max_added=settings.XREF_MAX_ADDED,
            file_diversity_enabled=settings.FILE_DIVERSITY_ENABLED,
            file_diversity_score_threshold=settings.FILE_DIVERSITY_SCORE_THRESHOLD,
            file_diversity_max_added=settings.FILE_DIVERSITY_MAX_ADDED,
        )
        if settings.SECTION_EXPANSION_ENABLED and result.chunks:
            # Before the prompt and the sources are built, so the [n] marks and the source list stay aligned.
            result.chunks = await asyncio.to_thread(
                expand_sections, result.chunks, get_library(request),
                settings.SECTION_MAX_TOKENS, settings.SECTION_CONTEXT_MAX_TOKENS,
            )
            result.chunks_used = len(result.chunks)
        return result
    except Exception:
        raise HTTPException(status_code=503, detail="Retrieval failed")


@router.post("/chat")
async def chat(
    request: Request, body: ChatRequest, response: Response,
    identity: Identity = Depends(get_identity),
):
    ambiguous_terms = getattr(request.app.state, "ambiguity_config", None)
    body.domains = _normalize_domains(body.domains)
    _validate_domains(body.domains, ambiguous_terms)  # reject bad input before it costs a token

    ctx = ChatContext(request, identity, generate_query_id())
    await ctx.admit()
    attach_guest_cookie(response, request, identity)
    try:
        return await _chat_impl(request, body, ctx)
    finally:
        _spawn(ctx.release())


async def _chat_impl(request: Request, body: ChatRequest, ctx: ChatContext):
    t_req = time.perf_counter()
    settings = get_settings()
    embedding_service = request.app.state.embedding_service
    db = request.app.state.mongodb
    registry = request.app.state.registry
    gw_router = getattr(request.app.state, "router", None)
    ewma = getattr(request.app.state, "ewma_tracker", None)

    query_id = ctx.query_id
    kb_version = getattr(request.app.state, "kb_version", "")
    query_embedding = embedding_service.embed_query(body.query)

    cached = await find_cached_response(
        db, query_embedding, settings.CACHE_SIMILARITY_THRESHOLD,
        embedding_model=settings.EMBEDDING_MODEL,
        kb_version=kb_version,
        domains=body.domains,
    )
    if cached:
        retrieval_m = _cache_retrieval_metadata()
        gw_m = _gateway_meta(
            query_type="cached", model=cached["model_used"], provider="cache",
            total_ms=_elapsed_ms(t_req), cached=True,
        )
        _spawn(ctx.log_query(
            db, query_id, body.query, body.domains, retrieval_m, gw_m,
            cached["response_text"], cached["sources"],
            cached=True, kb_version=kb_version,
        ))
        await ctx.charge("cache_hit")
        return {
            "query_id": query_id,
            "answer": cached["response_text"],
            "sources": cached["sources"],
            "retrieval": retrieval_m,
            "gateway": gw_m,
            "cached": True,
            "partial": False,
        }

    pipeline_result = await _run_retrieval(request, body.query, body.domains, settings)
    retrieval_meta = _retrieval_metadata(pipeline_result)

    if pipeline_result.layer in ("intent", "anchor") or not pipeline_result.chunks:
        answer = (
            pipeline_result.answer
            if pipeline_result.layer in ("intent", "anchor")
            else NO_INFO_ANSWER
        )
        gw_m = _gateway_meta(
            query_type=(
                pipeline_result.layer
                if pipeline_result.layer in ("intent", "anchor")
                else "full_search"
            ),
            total_ms=_elapsed_ms(t_req),
        )
        _spawn(ctx.log_query(
            db, query_id, body.query, body.domains, retrieval_meta, gw_m,
            answer, [], kb_version=kb_version,
        ))
        await ctx.charge(
            pipeline_result.layer if pipeline_result.layer in ("intent", "anchor") else "refusal"
        )
        return {
            "query_id": query_id,
            "answer": answer,
            "sources": [],
            "retrieval": retrieval_meta,
            "gateway": gw_m,
            "cached": False,
            "partial": False,
        }

    messages = _build_messages(body.query, pipeline_result.chunks)
    sources = _format_sources(pipeline_result.chunks)

    trace: dict = {}
    try:
        llm_response, classification = await gateway_complete(
            messages=messages,
            registry=registry,
            db=db,
            query_text=body.query,
            router=gw_router,
            ewma=ewma,
            deadline_s=settings.GATEWAY_DEADLINE_S,
            trace=trace,
        )
    except GatewayError as e:
        raise HTTPException(status_code=503, detail=str(e))

    _spawn(store_response(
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
        kb_version=kb_version,
        domains=body.domains,
    ))

    gw_m = _gateway_meta(
        query_type=classification.query_type,
        model=llm_response.model,
        provider=llm_response.provider,
        trace=trace,
        cost=llm_response.cost,
        latency_ms=llm_response.latency_ms,
        ttft_ms=llm_response.ttft_ms,
        total_ms=_elapsed_ms(t_req),
        tokens={
            "input": llm_response.input_tokens,
            "output": llm_response.output_tokens,
            "reasoning": llm_response.reasoning_tokens,
            "estimated": llm_response.tokens_estimated,
        },
    )
    _spawn(ctx.log_query(
        db, query_id, body.query, body.domains, retrieval_meta, gw_m,
        llm_response.text, sources, kb_version=kb_version,
    ))
    await ctx.charge("full_search", hyde=pipeline_result.hyde_triggered)

    return {
        "query_id": query_id,
        "answer": llm_response.text,
        "sources": sources,
        "retrieval": retrieval_meta,
        "gateway": gw_m,
        "cached": False,
        "partial": False,
    }


async def _whole(text: str):
    yield text


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


@router.get("/chat/stream")
async def chat_stream(
    request: Request,
    query: str = Query(...),
    domains: str | None = Query(None, description="Comma-separated domain IDs"),
    conversation_id: str | None = Query(None),
    identity: Identity = Depends(get_identity),
):
    ambiguous_terms = getattr(request.app.state, "ambiguity_config", None)
    domain_list = _normalize_domains(domains.split(",") if domains else None)
    _validate_domains(domain_list, ambiguous_terms)  # reject bad input before it costs a token

    ctx = ChatContext(request, identity, generate_query_id())
    ctx.original_query = query.strip()
    ctx.domains = domain_list
    if conversation_id:
        await ctx.load_conversation(conversation_id)  # 404 for someone else's, before any charge
    await ctx.admit()
    try:
        return await _stream_impl(request, query, domain_list, ctx)
    except BaseException:
        # Failed before a stream existed (retrieval or gateway error): free the slot now.
        _spawn(ctx.release())
        raise


async def _rewrite_for_followup(request: Request, ctx: ChatContext, history: list[tuple[str, str]], gw_router, ewma):
    """Run the rewrite step (or skip it); never raises."""
    state = request.app.state
    cfg = getattr(state, "rewrite_config", None)
    if cfg is None:
        return RewriteOutcome(query=ctx.original_query, original=ctx.original_query, skipped_reason="disabled")

    async def complete(messages):
        response, _ = await gateway_complete(
            messages=messages, registry=state.registry, db=state.mongodb,
            query_text=ctx.original_query, query_type="rewrite", router=gw_router, ewma=ewma,
            deadline_s=7.0,
        )
        return response.text, response.model

    return await rewrite_question(ctx.original_query, history, cfg, complete=complete)


@dataclass
class Turn:
    """One question being answered, independent of the transport that carries it.

    `events` yields the same payloads the SSE stream sends ({"token", "done": False} for text, then one
    final dict with "done": True). The SSE endpoint wraps each in `data: ...`; the voice WebSocket reads
    them directly. Closing `events` (or cancelling its consumer) stores what was written as a partial
    answer and caches nothing."""

    kind: str                                   # the cost kind: cache_hit | intent | anchor | refusal | full_search
    hyde: bool
    events: Any                                 # async generator of dicts
    ctx: "ChatContext"
    timings: dict = field(default_factory=dict)
    layer: str | None = None
    tokens_seen: bool = False
    answer_parts: list = field(default_factory=list)    # what has been written so far (shared with the generator)
    _snapshot: Any = None                       # () -> (sources, retrieval, gateway) for an unwritten partial answer

    def cost_kind(self, interrupted: bool) -> str:
        """What to charge. Interrupted before the model wrote anything: only the refusal-sized cost."""
        if interrupted and self.kind == "full_search" and not self.tokens_seen:
            return "refusal"
        return self.kind

    def snapshot(self) -> tuple[list, dict, dict]:
        """(sources, retrieval, gateway) as known right now: what a client may show before the answer ends."""
        return self._snapshot() if self._snapshot is not None else ([], {}, {})

    async def abort(self) -> None:
        """Make sure an interrupted turn leaves a partial assistant message behind (idempotent)."""
        if self._snapshot is not None:
            sources, retrieval, gateway = self.snapshot()
            if self.ctx.assistant_saved:
                await self.ctx.mark_assistant_partial()     # the model finished before the person stopped listening
            else:
                await self.ctx.save_assistant("".join(self.answer_parts), sources, retrieval, gateway, partial=True)

    async def finish(self, interrupted: bool = False) -> None:
        await self.ctx.finish(self.cost_kind(interrupted), self.hyde)


async def _events_to_sse(events):
    """Wrap a turn's events as SSE strings; closing this closes them (so a disconnect stores the partial)."""
    try:
        async for event in events:
            yield _sse(event)
    finally:
        with contextlib.suppress(BaseException):
            await events.aclose()


async def _stream_impl(request: Request, query: str, domain_list, ctx: ChatContext):
    """The SSE endpoint's turn: the shared turn, framed as server-sent events."""
    turn = await prepare_turn(request, domain_list, ctx)
    return ctx.stream(_events_to_sse(turn.events), turn.kind, hyde=turn.hyde)


async def prepare_turn(
    request, domain_list, ctx: ChatContext, style: str = "text", max_words: int = 120,
) -> Turn:
    """Everything up to the first byte of the answer, shared by text (SSE) and voice (WebSocket):
    rewrite a follow-up, look in the cache, retrieve, start the model. `request` is anything with
    `.app.state` (an HTTP request or a WebSocket).

    Returns a Turn whose `events` produce the answer. The conversation turn is already begun (the
    user's message is stored)."""
    t_req = time.perf_counter()
    timings: dict = {}
    answer_parts: list[str] = []                 # written so far; the Turn can store it if it is aborted
    query = ctx.original_query
    style_kw = {} if style == "text" else {"style": style}
    settings = get_settings()
    embedding_service = request.app.state.embedding_service
    db = request.app.state.mongodb
    registry = request.app.state.registry
    gw_router = getattr(request.app.state, "router", None)
    ewma = getattr(request.app.state, "ewma_tracker", None)
    rewrite_cfg = getattr(request.app.state, "rewrite_config", None)

    query_id = ctx.query_id
    kb_version = getattr(request.app.state, "kb_version", "")

    history: list[tuple[str, str]] = []
    if ctx.conversation is not None and rewrite_cfg is not None:
        history = await conv.recent_exchanges(db, ctx.conversation["_id"], rewrite_cfg.history_exchanges)
    t_rewrite = time.perf_counter()
    ctx.rewrite = await _rewrite_for_followup(request, ctx, history, gw_router, ewma)
    timings["rewrite_ms"] = _elapsed_ms(t_rewrite) if ctx.rewrite.llm_called else 0
    original = ctx.original_query
    query = ctx.rewrite.query  # retrieval, the cache and the log use the standalone question

    t_cache = time.perf_counter()
    query_embedding = await asyncio.to_thread(embedding_service.embed_query, query)      # CPU-bound: off the event loop

    cached = await find_cached_response(
        db, query_embedding, settings.CACHE_SIMILARITY_THRESHOLD,
        embedding_model=settings.EMBEDDING_MODEL,
        kb_version=kb_version,
        domains=domain_list,
        **style_kw,
    )
    timings["cache_ms"] = _elapsed_ms(t_cache)
    if cached:
        async def stream_cached():
            retrieval_m = _cache_retrieval_metadata()
            gw_m = _gateway_meta(
                query_type="cached", model=cached["model_used"], provider="cache",
                total_ms=_elapsed_ms(t_req), cached=True,
            )
            async for chunk in (_whole(cached["response_text"]) if style == "voice" else pace_cached_text(cached["response_text"])):
                yield ({"token": chunk, "done": False})
            await ctx.save_assistant(cached["response_text"], cached["sources"], retrieval_m, gw_m)
            yield ({
                "token": "",
                "done": True,
                "query_id": query_id,
                "sources": cached["sources"],
                "retrieval": retrieval_m,
                "gateway": gw_m,
                "cached": True,
                "partial": False,
            })
            _spawn(ctx.log_query(
                db, query_id, query, domain_list, retrieval_m, gw_m,
                cached["response_text"], cached["sources"],
                cached=True, kb_version=kb_version,
            ))

        await ctx.begin_turn(query)
        return Turn("cache_hit", False, stream_cached(), ctx, timings, layer="cache", tokens_seen=False,
                    _snapshot=lambda: (cached["sources"], _cache_retrieval_metadata(), _gateway_meta(
                        query_type="cached", model=cached["model_used"], provider="cache", total_ms=_elapsed_ms(t_req), cached=True)))

    t_retrieval = time.perf_counter()
    pipeline_result = await _run_retrieval(request, query, domain_list, settings, query_embedding)
    timings["retrieval_ms"] = _elapsed_ms(t_retrieval)
    retrieval_meta = _retrieval_metadata(pipeline_result)

    if pipeline_result.layer in ("intent", "anchor") or not pipeline_result.chunks:
        precomputed = pipeline_result.layer in ("intent", "anchor")
        answer = pipeline_result.answer if precomputed else NO_INFO_ANSWER

        async def stream_no_llm():
            if precomputed:
                async for chunk in (_whole(answer) if style == "voice" else pace_cached_text(answer)):
                    yield ({"token": chunk, "done": False})
            else:
                yield ({"token": answer, "done": False})
            gw_m = _gateway_meta(
                query_type=pipeline_result.layer if precomputed else "full_search",
                total_ms=_elapsed_ms(t_req),
            )
            await ctx.save_assistant(answer, [], retrieval_meta, gw_m)
            yield ({
                "token": "",
                "done": True,
                "query_id": query_id,
                "sources": [],
                "retrieval": retrieval_meta,
                "gateway": gw_m,
                "cached": False,
                "partial": False,
            })
            _spawn(ctx.log_query(
                db, query_id, query, domain_list, retrieval_meta, gw_m,
                answer, [], kb_version=kb_version,
            ))

        await ctx.begin_turn(query)
        return Turn(
            pipeline_result.layer if precomputed else "refusal", False, stream_no_llm(), ctx, timings,
            layer=pipeline_result.layer, _snapshot=lambda: ([], retrieval_meta, _gateway_meta(
                query_type=pipeline_result.layer if precomputed else "full_search", total_ms=_elapsed_ms(t_req))),
        )

    history_text = format_history_for_answer(history, rewrite_cfg) if rewrite_cfg else ""
    messages = _build_messages(
        original, pipeline_result.chunks, history_text,
        standalone=ctx.rewritten_query, style=style, max_words=max_words,
    )
    sources = _format_sources(pipeline_result.chunks)

    trace: dict = {}
    t_llm0 = time.perf_counter()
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
                trace=trace,
            )
        )
    except GatewayError as e:
        raise HTTPException(status_code=503, detail=str(e))
    timings["llm_first_token_ms"] = _elapsed_ms(t_llm0)         # gateway_stream returns once the first token is in

    def live_gateway_meta(t_gen: float) -> dict:
        last = (trace.get("attempts") or [{}])[-1]
        return _gateway_meta(
            query_type=classification.query_type,
            model=model_name,
            provider=provider_name,
            trace=trace,
            latency_ms=last.get("latency_ms", _elapsed_ms(t_gen)),
            ttft_ms=last.get("ttft_ms"),
            total_ms=_elapsed_ms(t_req),
            tokens={
                "input": last.get("input_tokens", 0),
                "output": last.get("output_tokens", 0),
                "reasoning": last.get("reasoning_tokens", 0),
                "estimated": bool(last.get("tokens_estimated", True)),
            },
        )

    async def stream_live():
        t_gen = time.perf_counter()
        full_answer = answer_parts

        try:
            source = token_gen if style == "voice" else pace_tokens(token_gen)     # smoothing is for typing, not for speech
            async for chunk in source:
                full_answer.append(chunk)
                yield ({"token": chunk, "done": False})
        except Exception:
            # The provider failed mid-answer: tell the client, keep what was written, cache nothing.
            answer_text = "".join(full_answer)
            gw_m = live_gateway_meta(t_gen)
            await ctx.save_assistant(answer_text, sources, retrieval_meta, gw_m, partial=True)
            yield ({
                "token": "",
                "done": True,
                "query_id": query_id,
                "error": "generation interrupted",
                "partial": True,
                "sources": sources,
                "retrieval": retrieval_meta,
                "gateway": gw_m,
                "cached": False,
            })
            _spawn(ctx.log_query(
                db, query_id, query, domain_list, retrieval_meta, gw_m,
                answer_text, sources, kb_version=kb_version, partial=True,
            ))
            return
        except BaseException:
            # The client went away (Stop button, closed tab): GeneratorExit / CancelledError.
            # Store what was written as a partial answer; nothing is cached. Scheduled as tasks
            # because the request is being torn down.
            answer_text = "".join(full_answer)
            gw_m = live_gateway_meta(t_gen)
            _spawn(ctx.save_assistant(answer_text, sources, retrieval_meta, gw_m, partial=True))
            _spawn(ctx.log_query(
                db, query_id, query, domain_list, retrieval_meta, gw_m,
                answer_text, sources, kb_version=kb_version, partial=True,
            ))
            raise

        answer_text = "".join(full_answer)

        if answer_text:
            _spawn(store_response(
                db=db,
                query_text=query,
                query_embedding=query_embedding,
                response_text=answer_text,
                sources=sources,
                model_used=model_name,
                tokens_used={"input": 0, "output": 0},
                embedding_model=settings.EMBEDDING_MODEL,
                kb_version=kb_version,
                domains=domain_list,
                **style_kw,
            ))

        gw_m = live_gateway_meta(t_gen)
        await ctx.save_assistant(answer_text, sources, retrieval_meta, gw_m)
        yield ({
            "token": "",
            "done": True,
            "query_id": query_id,
            "sources": sources,
            "retrieval": retrieval_meta,
            "gateway": gw_m,
            "cached": False,
            "partial": False,
        })
        _spawn(ctx.log_query(
            db, query_id, query, domain_list, retrieval_meta, gw_m,
            answer_text, sources, kb_version=kb_version,
        ))

    await ctx.begin_turn(query)
    return Turn("full_search", pipeline_result.hyde_triggered, stream_live(), ctx, timings,
                layer=pipeline_result.layer, answer_parts=answer_parts,
                _snapshot=lambda: (sources, retrieval_meta, live_gateway_meta(t_llm0)))
