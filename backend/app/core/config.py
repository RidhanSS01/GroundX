from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        extra="ignore",
    )

    MONGODB_URI: str = "mongodb://localhost:27017"
    MONGODB_DB_NAME: str = "groundx"
    REDIS_URL: str = "redis://localhost:6379"
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333

    LLM_BASE_URL: str = "http://localhost:11434/v1"
    LLM_MODEL: str = "llama3.2"
    LLM_API_KEY: str = "ollama"
    OLLAMA_BASE_URL: str = "http://localhost:11434"

    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    GROQ_API_KEY: str = ""
    CEREBRAS_API_KEY: str = ""
    OPENROUTER_API_KEY: str = ""
    GITHUB_MODELS_TOKEN: str = ""
    AZURE_SPEECH_KEY: str = ""
    AZURE_SPEECH_REGION: str = ""

    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    EMBEDDING_QUERY_PREFIX: str = "Represent this sentence for searching relevant passages: "
    QDRANT_COLLECTION: str = "kb_chunks"
    DOMAINS_CONFIG_PATH: str = "config/domains.yaml"
    # Where the knowledge base markdown lives and where eval runs are saved (relative to the project root).
    KB_DIR: str = "data/kb"
    EVAL_RESULTS_DIR: str = "eval_results"
    CHUNK_SIZE: int = 400
    CHUNK_OVERLAP: int = 50
    TOP_K: int = 5
    RELEVANCE_THRESHOLD: float = 0.20
    CACHE_SIMILARITY_THRESHOLD: float = 0.92
    MODELS_CONFIG_PATH: str = "config/models.yaml"
    ROUTING_CONFIG_PATH: str = "config/routing.yaml"
    PROVIDERS_CONFIG_PATH: str = "config/providers.yaml"
    LLM_REQUEST_TIMEOUT: int = 30

    ANCHOR_COLLECTION: str = "semantic_anchors"
    ANCHOR_THRESHOLD: float = 0.92
    HYDE_TRIGGER_THRESHOLD: float = 0.25
    MMR_LAMBDA: float = 0.85
    RRF_K: int = 60
    INTENTS_CONFIG_PATH: str = "config/intents.yaml"
    ANCHORS_DATA_PATH: str = "data/anchors.yaml"
    RERANKER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    RERANK_CANDIDATES: int = 20
    RERANK_ENABLED: bool = True

    # Structure-aware retrieval (off by default). "Tokens" are words, as in CHUNK_SIZE.
    XREF_ENABLED: bool = False                # cross-reference resolution over `related:` links
    XREF_SCORE_THRESHOLD: float = 0.35        # min rerank score for a related chunk to be admitted
    XREF_MAX_ADDED: int = 2                   # cap on related chunks admitted per query
    # Same swap rule, but from files already in the reranked candidates: no links, no extra search.
    FILE_DIVERSITY_ENABLED: bool = False
    FILE_DIVERSITY_SCORE_THRESHOLD: float = 0.35
    FILE_DIVERSITY_MAX_ADDED: int = 2
    SECTION_EXPANSION_ENABLED: bool = False   # give the model the full H2 section instead of the chunk
    SECTION_MAX_TOKENS: int = 600             # larger sections are not expanded
    SECTION_CONTEXT_MAX_TOKENS: int = 2000    # no further expansion once a query's context would exceed this

    GATEWAY_DEADLINE_S: float = 45.0
    CB_FAILURE_THRESHOLD: int = 3
    CB_COOLDOWN_S: float = 30.0
    CB_MAX_COOLDOWN_S: float = 300.0
    RETRY_BASE_S: float = 0.5
    RETRY_CAP_S: float = 4.0
    EWMA_ALPHA: float = 0.2
    ENV: str = "dev"
    # "fake" swaps every provider for a deterministic fake adapter (end-to-end tests); refused when ENV=prod.
    LLM_MODE: str = "real"

    # --- Auth ---
    JWT_SECRET: str = ""
    JWT_ISSUER: str = "groundx"
    JWT_AUDIENCE: str = "groundx-api"
    ACCESS_TOKEN_TTL_S: int = 15 * 60
    REFRESH_TOKEN_TTL_S: int = 30 * 24 * 3600
    REFRESH_GRACE_S: int = 10
    EMAIL_TOKEN_TTL_S: int = 60 * 60
    RECENT_LOGIN_S: int = 10 * 60

    COOKIE_ACCESS: str = "gx_access"
    COOKIE_REFRESH: str = "gx_refresh"
    COOKIE_CSRF: str = "gx_csrf"
    COOKIE_GUEST: str = "gx_guest"
    COOKIE_OAUTH_STATE: str = "gx_oauth_state"
    COOKIE_SECURE: bool = False

    FRONTEND_URL: str = "http://localhost:3000"
    API_PUBLIC_URL: str = "http://localhost:8000"
    CORS_ORIGINS: str = "http://localhost:3000"
    TRUSTED_PROXIES: str = ""

    GITHUB_CLIENT_ID: str = ""
    GITHUB_CLIENT_SECRET: str = ""
    GITHUB_USE_PKCE: bool = True

    PLANS_CONFIG_PATH: str = "config/plans.yaml"

    # "fake" uses fake VAD, STT and TTS (no models, no network): tests and the e2e stack. Refused in prod.
    VOICE_MODE: str = "real"
    VOICE_CONFIG_PATH: str = "config/voice.yaml"

    # Milliseconds the fake LLM waits per streamed token group (LLM_MODE=fake only).
    FAKE_LLM_DELAY_MS: int = 0

    @model_validator(mode="after")
    def _llm_mode_is_safe(self):
        if self.LLM_MODE not in ("real", "fake"):
            raise ValueError("LLM_MODE must be 'real' or 'fake'")
        if self.VOICE_MODE not in ("real", "fake"):
            raise ValueError("VOICE_MODE must be 'real' or 'fake'")
        if self.VOICE_MODE == "fake" and self.ENV.lower() in ("prod", "production"):
            raise ValueError("VOICE_MODE=fake is not allowed when ENV=prod")
        if self.LLM_MODE == "fake" and self.ENV.lower() in ("prod", "production"):
            # The fake model answers every question with canned text: it must never serve real users.
            raise ValueError("LLM_MODE=fake is not allowed when ENV=prod")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
