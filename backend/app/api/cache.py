from fastapi import APIRouter, Request

from app.services.cache import clear_cache, get_cache_stats

router = APIRouter(prefix="/api/cache")


@router.get("/stats")
async def cache_stats(request: Request):
    stats = await get_cache_stats(request.app.state.mongodb)
    return stats


@router.delete("")
async def delete_cache(request: Request):
    deleted = await clear_cache(request.app.state.mongodb)
    return {"deleted": deleted}
