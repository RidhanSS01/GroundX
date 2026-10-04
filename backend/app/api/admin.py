from fastapi import APIRouter, Request

from app.services.gateway import get_cost_stats

router = APIRouter(prefix="/api/admin")


@router.get("/models")
async def list_models(request: Request):
    registry = request.app.state.registry
    return {"models": registry.to_dict()}


@router.get("/routing")
async def show_routing(request: Request):
    registry = request.app.state.registry
    return {"routing": registry.routes_to_dict()}


@router.post("/reload-config")
async def reload_config(request: Request):
    registry = request.app.state.registry
    registry.reload()
    return {
        "status": "reloaded",
        "models_count": len(registry.models),
        "routes_count": len(registry.routes),
    }


@router.get("/costs")
async def costs(request: Request, period: str = "today"):
    db = request.app.state.mongodb
    stats = await get_cost_stats(db, period)
    return stats
