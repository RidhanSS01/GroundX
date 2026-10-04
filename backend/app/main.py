from contextlib import asynccontextmanager

import motor.motor_asyncio
import redis.asyncio as aioredis
from fastapi import FastAPI
from qdrant_client import AsyncQdrantClient

from app.api.cache import router as cache_router
from app.api.chat import router as chat_router
from app.api.health import router as health_router
from app.core.config import get_settings
from app.services.embeddings import EmbeddingService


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

    yield

    mongo_client.close()
    await app.state.redis.aclose()
    await app.state.qdrant.close()


app = FastAPI(title="GroundX API", version="0.1.0", lifespan=lifespan)
app.include_router(health_router)
app.include_router(chat_router)
app.include_router(cache_router)
