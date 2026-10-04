from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/health")
async def health_check(request: Request):
    services = {}

    try:
        await request.app.state.mongodb.command("ping")
        services["mongodb"] = "connected"
    except Exception:
        services["mongodb"] = "disconnected"

    try:
        await request.app.state.redis.ping()
        services["redis"] = "connected"
    except Exception:
        services["redis"] = "disconnected"

    try:
        await request.app.state.qdrant.get_collections()
        services["qdrant"] = "connected"
    except Exception:
        services["qdrant"] = "disconnected"

    all_connected = all(v == "connected" for v in services.values())

    return {
        "status": "ok" if all_connected else "degraded",
        "services": services,
    }
