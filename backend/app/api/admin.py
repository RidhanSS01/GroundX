from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.services.gateway import get_cost_stats

router = APIRouter(prefix="/api/admin")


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
    breaker = request.app.state.circuit_breaker
    quota = request.app.state.quota_tracker
    ewma = request.app.state.ewma_tracker

    result = []
    for name, cfg in provider_registry.providers.items():
        info = {
            "provider": name,
            "enabled": cfg.enabled,
            "disabled_reason": cfg.disabled_reason,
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

    return {"providers": result}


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

    provider_registry = init_adapters(settings=settings)
    request.app.state.provider_registry = provider_registry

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


@router.post("/rebuild-bm25")
async def rebuild_bm25(request: Request):
    from app.core.config import get_settings
    settings = get_settings()
    bm25_index = getattr(request.app.state, "bm25_index", None)
    if not bm25_index:
        return {"status": "error", "message": "BM25 index not initialized"}
    count = await bm25_index.build(
        request.app.state.qdrant, settings.QDRANT_COLLECTION,
    )
    return {"status": "rebuilt", "doc_count": count}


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
