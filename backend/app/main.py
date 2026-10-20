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
from app.api.kb import router as kb_router, load_ambiguity_config
from app.core.config import get_settings
from app.services.anchor_matcher import AnchorMatcher
from app.services.bm25_index import BM25Index
from app.services.embeddings import EmbeddingService
from app.services.gateway import EWMATracker
from app.services.gateway.circuit_breaker import CircuitBreaker
from app.services.gateway.quota import QuotaTracker
from app.services.gateway.router import Router
from app.services.intent_matcher import IntentMatcher
from app.services.reranker import Reranker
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

    app.state.embedding_service = EmbeddingService(
        settings.EMBEDDING_MODEL, query_prefix=settings.EMBEDDING_QUERY_PREFIX,
    )

    project_root = Path(__file__).resolve().parent.parent.parent
    models_path = project_root / settings.MODELS_CONFIG_PATH
    routing_path = project_root / settings.ROUTING_CONFIG_PATH
    app.state.registry = ModelRegistry(str(models_path), str(routing_path))

    provider_registry = init_adapters(settings=settings)
    app.state.provider_registry = provider_registry

    intents_path = project_root / settings.INTENTS_CONFIG_PATH
    app.state.intent_matcher = IntentMatcher(str(intents_path))

    app.state.anchor_matcher = AnchorMatcher(
        collection_name=settings.ANCHOR_COLLECTION,
        threshold=settings.ANCHOR_THRESHOLD,
    )

    if settings.RERANK_ENABLED:
        app.state.reranker = Reranker(settings.RERANKER_MODEL)
    else:
        app.state.reranker = None

    bm25_index = BM25Index()
    count = await bm25_index.build(app.state.qdrant, settings.QDRANT_COLLECTION)
    app.state.bm25_index = bm25_index

    app.state.ambiguity_config = load_ambiguity_config()

    breaker = CircuitBreaker(
        failure_threshold=settings.CB_FAILURE_THRESHOLD,
        cooldown_s=settings.CB_COOLDOWN_S,
        max_cooldown_s=settings.CB_MAX_COOLDOWN_S,
    )
    app.state.circuit_breaker = breaker

    quota = QuotaTracker(app.state.redis)
    app.state.quota_tracker = quota

    ewma = EWMATracker(alpha=settings.EWMA_ALPHA)
    app.state.ewma_tracker = ewma

    app.state.router = Router(
        model_registry=app.state.registry,
        provider_registry=provider_registry,
        circuit_breaker=breaker,
        quota_tracker=quota,
        ewma_tracker=ewma,
    )

    db = app.state.mongodb
    await db.llm_usage_log.create_index("timestamp")
    await db.response_cache.create_index("embedding_model")
    await db.response_cache.create_index("created_at")

    yield

    mongo_client.close()
    await app.state.redis.aclose()
    await app.state.qdrant.close()


app = FastAPI(title="GroundX API", version="0.2.0", lifespan=lifespan)
app.include_router(health_router)
app.include_router(chat_router)
app.include_router(cache_router)
app.include_router(admin_router)
app.include_router(kb_router)
