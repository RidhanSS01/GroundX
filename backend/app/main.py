from contextlib import asynccontextmanager
from pathlib import Path

import motor.motor_asyncio
import redis.asyncio as aioredis
from fastapi import FastAPI
from qdrant_client import AsyncQdrantClient

from app.adapters import init_adapters
from app.api.admin import router as admin_router
from app.api.cache import router as cache_router
from app.api.chat import router as chat_router
from app.api.health import router as health_router
from app.core.config import get_settings
from app.services.embeddings import EmbeddingService
from app.services.registry import ModelRegistry


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()

    mongo_client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGODB_URI)
    app.state.mongodb = mongo_client[settings.MONGODB_DB_NAME]

    app.state.redis = aioredis.from_url(settings.REDIS_URL)

    app.state.qdrant = AsyncQdrantClient(
        host=settings.QDRANT_HOST, port=settings.QDRANT_PORT
    )

    app.state.embedding_service = EmbeddingService(settings.EMBEDDING_MODEL)

    project_root = Path(__file__).resolve().parent.parent.parent
    models_path = project_root / settings.MODELS_CONFIG_PATH
    routing_path = project_root / settings.ROUTING_CONFIG_PATH
    app.state.registry = ModelRegistry(str(models_path), str(routing_path))

    init_adapters()

    yield

    mongo_client.close()
    await app.state.redis.aclose()
    await app.state.qdrant.close()


app = FastAPI(title="GroundX API", version="0.1.0", lifespan=lifespan)
app.include_router(health_router)
app.include_router(chat_router)
app.include_router(cache_router)
app.include_router(admin_router)
