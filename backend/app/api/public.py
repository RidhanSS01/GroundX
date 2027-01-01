"""Public (no sign-in) endpoints for the landing page."""
import asyncio
import os
import time

from fastapi import APIRouter, HTTPException, Request

from app.api.kb import get_library, load_domains_config
from app.core.config import get_settings
from app.services.public_stats import build_public_stats

router = APIRouter(prefix="/api/public")

CACHE_TTL_S = 3600
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def resolve_path(relative: str) -> str:
    return relative if os.path.isabs(relative) else os.path.join(PROJECT_ROOT, relative)


@router.get("/stats")
async def public_stats(request: Request):
    """Retrieval-eval numbers and document counts, cached for an hour.

    Only a successful result is cached, so a transient failure is retried on the next request
    instead of being served for an hour."""
    state = request.app.state
    clock = getattr(state, "clock", time.time)
    cached = getattr(state, "public_stats_cache", None)
    if cached and clock() - cached[0] < CACHE_TTL_S:
        return cached[1]
    settings = get_settings()
    try:
        stats = await asyncio.to_thread(
            build_public_stats, resolve_path(settings.EVAL_RESULTS_DIR), get_library(request), load_domains_config(),
        )
    except Exception:
        raise HTTPException(503, detail="stats are temporarily unavailable")
    if stats["eval"] is None:
        raise HTTPException(503, detail="no evaluation results are available")
    state.public_stats_cache = (clock(), stats)
    return stats
