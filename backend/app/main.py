import logging
from contextlib import asynccontextmanager
from pathlib import Path

import motor.motor_asyncio
import redis.asyncio as aioredis
from fastapi import FastAPI
from qdrant_client import AsyncQdrantClient

from app.adapters import init_adapters
from app.api.admin import router as admin_router
from app.api.admin_dashboard import router as admin_dashboard_router
from app.api.auth import router as auth_router
from app.api.cache import router as cache_router
from app.api.chat import router as chat_router
from app.api.conversations import router as conversations_router
from app.api.feedback import migrate_legacy_feedback, router as feedback_router
from app.api.github_auth import router as github_router
from app.api.health import router as health_router
from app.api.kb import library_for, load_ambiguity_config, router as kb_router
from app.api.me import router as me_router
from app.api.public import router as public_router
from app.api.voice_ws import router as voice_router
from app.auth.repo import ensure_indexes as ensure_auth_indexes
from app.auth.setup import configure_security, init_auth_state
from app.core.config import get_settings
from app.ratelimit.limiter import RateLimiter
from app.ratelimit.plans import load_plans
from app.services import conversations as conversations_service
from app.services.rewrite import load_rewrite_config
from app.voice.config import load_voice_config
from app.voice.services import build_voice_services
from app.services.anchor_matcher import AnchorMatcher
from app.services.bm25_index import BM25Index
from app.services.embeddings import EmbeddingService
from app.services.gateway import EWMATracker
from app.services.gateway.circuit_breaker import CircuitBreaker
from app.services.gateway.quota import QuotaTracker
from app.services.gateway.router import Router
from app.services.intent_matcher import IntentMatcher
from app.services.kb_version import compute_kb_version
from app.services.reranker import Reranker
from app.services.registry import ModelRegistry


def _configure_app_logging() -> None:
    """uvicorn only configures its own loggers; without this the app's INFO lines (including the
    dev console email with the verification/reset link) would be silently dropped."""
    app_logger = logging.getLogger("app")
    app_logger.setLevel(logging.INFO)
    if not app_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:%(name)s:%(message)s"))
        app_logger.addHandler(handler)
        app_logger.propagate = False


_configure_app_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()

    mongo_client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGODB_URI)
    app.state.mongodb = mongo_client[settings.MONGODB_DB_NAME]

    app.state.redis = aioredis.from_url(settings.REDIS_URL)

    # Fails startup outside dev when JWT_SECRET is missing or under 32 bytes.
    init_auth_state(
        app, settings=settings, db=app.state.mongodb, redis=app.state.redis,
    )
    project_root_for_plans = Path(__file__).resolve().parent.parent.parent
    app.state.plans = load_plans(str(project_root_for_plans / settings.PLANS_CONFIG_PATH))
    app.state.limiter = RateLimiter(app.state.redis, app.state.plans)
    app.state.rewrite_config = load_rewrite_config(str(project_root_for_plans / "config" / "rewrite.yaml"))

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
    app.state.related_map = library_for(app).related_map()

    app.state.ambiguity_config = load_ambiguity_config()

    try:
        app.state.kb_version = await compute_kb_version(
            app.state.qdrant, settings.QDRANT_COLLECTION,
        )
    except Exception:
        app.state.kb_version = ""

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

    # Voice: config is validated now (a mistake stops startup); the models load in the background.
    app.state.voice = build_voice_services(
        load_voice_config(str(project_root / settings.VOICE_CONFIG_PATH)), settings, project_root,
        provider_registry=provider_registry, quota=quota,
    )
    app.state.voice.start_loading()

    db = app.state.mongodb
    await ensure_auth_indexes(db)
    await conversations_service.ensure_indexes(db)
    await db.llm_usage_log.create_index("timestamp")
    await db.response_cache.create_index("embedding_model")
    await db.response_cache.create_index("created_at")
    await db.query_log.create_index("created_at")
    await db.query_log.create_index("query_id", unique=True)
    await db.query_log.create_index("layer")
    await db.query_log.create_index("feedback.rating")
    await db.query_log.create_index("top_rerank_score")
    await db.kb_reports.create_index("created_at")
    await db.feedback.create_index("created_at")
    await db.users.create_index("created_at")
    try:
        await migrate_legacy_feedback(db)
        await db.feedback.create_index("query_id", unique=True)
    except Exception:
        logging.getLogger(__name__).warning(
            "Feedback migration/index failed", exc_info=True,
        )

    yield

    await app.state.voice.aclose()
    await provider_registry.aclose()          # each provider's shared HTTP client
    mongo_client.close()
    await app.state.redis.aclose()
    await app.state.qdrant.close()


app = FastAPI(title="GroundX API", version="0.2.0", lifespan=lifespan)
configure_security(app, get_settings())
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(github_router)
app.include_router(me_router)
app.include_router(chat_router)
app.include_router(conversations_router)
app.include_router(cache_router)
app.include_router(admin_router)
app.include_router(admin_dashboard_router)
app.include_router(kb_router)
app.include_router(public_router)
app.include_router(voice_router)
app.include_router(feedback_router)
