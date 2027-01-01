import asyncio
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.kb import get_library, library_for, load_domains_config
from app.auth.deps import require_admin
from app.core.config import get_settings
from app.services.cache import clear_cache
from app.services.gateway import get_cost_stats
from app.services.kb_ingest import load_document, reingest_file
from app.services.kb_review import ReviewError, set_reviewed
from app.services.kb_version import compute_kb_version

router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])


class ChaosRequest(BaseModel):
    enabled: bool = False
    rate_limit_pct: float = Field(0.0, ge=0, le=100)
    timeout_pct: float = Field(0.0, ge=0, le=100)
    server_error_pct: float = Field(0.0, ge=0, le=100)
    latency_ms: int = Field(0, ge=0)
    stream_interrupt_pct: float = Field(0.0, ge=0, le=100)
    providers: list[str] = Field(default_factory=list)


@router.get("/models")
async def list_models(request: Request):
    registry = request.app.state.registry
    return {"models": registry.to_dict()}


@router.get("/routing")
async def show_routing(request: Request):
    registry = request.app.state.registry
    return {"routing": registry.routes_to_dict()}


@router.get("/providers")
async def list_providers(request: Request):
    provider_registry = request.app.state.provider_registry
    registry = request.app.state.registry
    breaker = request.app.state.circuit_breaker
    quota = request.app.state.quota_tracker
    ewma = request.app.state.ewma_tracker

    result = []
    for name, cfg in provider_registry.providers.items():
        disabled_models = [
            m.name for m in registry.models.values()
            if m.provider == name and not m.available
        ]
        info = {
            "provider": name,
            "enabled": cfg.enabled,
            "disabled_reason": cfg.disabled_reason,
            "disabled_models": disabled_models,
            "limits": cfg.limits,
            "data_used_for_training": cfg.data_used_for_training,
            "circuit": breaker.get_state(name),
        }
        if quota:
            info["quota_usage"] = await quota.get_usage(name)
        if ewma:
            info["ewma_ttft_ms"] = ewma.get_ttft(name)
            info["ewma_latency_ms"] = ewma.get_latency(name)
        result.append(info)

    limiter = getattr(request.app.state, "limiter", None)
    return {
        "providers": result,
        "rate_limiter": {"fail_open_count": limiter.fail_open_count if limiter else None},
    }


@router.post("/reload-config")
async def reload_config(request: Request):
    from app.adapters import init_adapters
    from app.services.gateway.router import Router

    settings = request.app.state.settings if hasattr(request.app.state, "settings") else None
    if settings is None:
        from app.core.config import get_settings
        settings = get_settings()

    registry = request.app.state.registry
    if not registry.reload():
        raise HTTPException(400, "Config validation failed — check server logs for details")

    from app.adapters import close_adapters

    old_adapters = list(request.app.state.provider_registry.adapters.values())
    provider_registry = init_adapters(settings=settings)
    request.app.state.provider_registry = provider_registry
    await close_adapters(old_adapters)        # the replaced adapters' shared clients

    request.app.state.router = Router(
        model_registry=registry,
        provider_registry=provider_registry,
        circuit_breaker=request.app.state.circuit_breaker,
        quota_tracker=request.app.state.quota_tracker,
        ewma_tracker=request.app.state.ewma_tracker,
    )

    return {
        "status": "reloaded",
        "models_count": len(registry.models),
        "routes_count": len(registry.routes),
        "providers_enabled": sum(
            1 for p in provider_registry.providers.values() if p.enabled
        ),
        "providers_disabled": sum(
            1 for p in provider_registry.providers.values() if not p.enabled
        ),
    }


@router.get("/costs")
async def costs(request: Request, period: str = "today"):
    db = request.app.state.mongodb
    stats = await get_cost_stats(db, period)
    return stats


async def refresh_kb_state(app) -> tuple[int, str]:
    """Rebuild the BM25 index and related-docs map, and recompute kb_version from what is in Qdrant now."""
    settings = get_settings()
    count = await app.state.bm25_index.build(app.state.qdrant, settings.QDRANT_COLLECTION)
    app.state.kb_version = await compute_kb_version(app.state.qdrant, settings.QDRANT_COLLECTION)
    app.state.related_map = await asyncio.to_thread(library_for(app).related_map)
    return count, app.state.kb_version


@router.post("/rebuild-bm25")
async def rebuild_bm25(request: Request):
    if not getattr(request.app.state, "bm25_index", None):
        return {"status": "error", "message": "BM25 index not initialized"}
    count, version = await refresh_kb_state(request.app)
    return {"status": "rebuilt", "doc_count": count, "kb_version": version}


class ReviewRequest(BaseModel):
    domain: str
    topic: str
    reviewed: bool


@router.post("/kb/review")
async def review_doc(body: ReviewRequest, request: Request):
    """Mark a document reviewed or unreviewed: dev only.

    In production the knowledge base is changed in git and re-ingested, so a web request must
    not be able to rewrite repository files on the server. Here the same function as
    `scripts/kb_review.py --mark/--unmark` edits the frontmatter, then only that file is
    re-embedded and stored, BM25 is rebuilt and kb_version changes (which also invalidates
    cached answers, whose sources carry the old flag)."""
    settings = get_settings()
    if settings.ENV != "dev":
        raise HTTPException(403, detail="reviewing from the web is only available in the dev environment")

    library = get_library(request)
    doc = await asyncio.to_thread(library.get, body.domain, body.topic)
    if doc is None:
        raise HTTPException(404, detail="document not found")
    previous_version = getattr(request.app.state, "kb_version", "")

    try:
        await asyncio.to_thread(set_reviewed, os.path.join(library.root, doc.filename), body.reviewed)
        fresh = await asyncio.to_thread(library.get, body.domain, body.topic)
        document = await asyncio.to_thread(load_document, library.root, doc.filename)
    except ReviewError as exc:
        raise HTTPException(400, detail=str(exc))

    chunks = await reingest_file(
        request.app.state.qdrant, settings.QDRANT_COLLECTION, request.app.state.embedding_service, settings, document,
    )
    _, version = await refresh_kb_state(request.app)
    await clear_cache(request.app.state.mongodb)
    return {
        "domain": fresh.domain, "topic": fresh.topic, "reviewed": fresh.reviewed,
        "last_reviewed": fresh.last_reviewed, "chunks": chunks,
        "kb_version": version, "previous_kb_version": previous_version,
    }


@router.post("/chaos")
async def set_chaos(body: ChaosRequest, request: Request):
    from app.core.config import get_settings
    if get_settings().ENV != "dev":
        raise HTTPException(403, "Chaos injection only available in dev environment")

    from app.adapters.chaos import ChaosAdapter, get_chaos_config, set_chaos_config

    config = set_chaos_config(
        enabled=body.enabled,
        rate_limit_pct=body.rate_limit_pct,
        timeout_pct=body.timeout_pct,
        server_error_pct=body.server_error_pct,
        latency_ms=body.latency_ms,
        stream_interrupt_pct=body.stream_interrupt_pct,
        providers=body.providers,
    )

    provider_registry = request.app.state.provider_registry
    for name, adapter in list(provider_registry.adapters.items()):
        if isinstance(adapter, ChaosAdapter):
            adapter._config = config
        elif body.enabled:
            provider_registry.adapters[name] = ChaosAdapter(adapter, config)

    if not body.enabled:
        for name, adapter in list(provider_registry.adapters.items()):
            if isinstance(adapter, ChaosAdapter):
                provider_registry.adapters[name] = adapter._wrapped

    return {"status": "updated", "chaos": config.to_dict()}


@router.get("/chaos")
async def get_chaos():
    from app.adapters.chaos import get_chaos_config
    return {"chaos": get_chaos_config().to_dict()}
