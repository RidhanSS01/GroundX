from functools import lru_cache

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
    MMR_LAMBDA: float = 0.7
    RRF_K: int = 60
    INTENTS_CONFIG_PATH: str = "config/intents.yaml"
    ANCHORS_DATA_PATH: str = "data/anchors.yaml"
    RERANKER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    RERANK_CANDIDATES: int = 20
    RERANK_ENABLED: bool = True

    GATEWAY_DEADLINE_S: float = 45.0
    CB_FAILURE_THRESHOLD: int = 3
    CB_COOLDOWN_S: float = 30.0
    CB_MAX_COOLDOWN_S: float = 300.0
    RETRY_BASE_S: float = 0.5
    RETRY_CAP_S: float = 4.0
    EWMA_ALPHA: float = 0.2
    ENV: str = "dev"


@lru_cache
def get_settings() -> Settings:
    return Settings()
