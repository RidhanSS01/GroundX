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

    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    AZURE_SPEECH_KEY: str = ""
    AZURE_SPEECH_REGION: str = ""

    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"
    QDRANT_COLLECTION: str = "dsa_knowledge"
    CHUNK_SIZE: int = 400
    CHUNK_OVERLAP: int = 50
    TOP_K: int = 5
    RELEVANCE_THRESHOLD: float = 0.4
    CACHE_SIMILARITY_THRESHOLD: float = 0.92
    MODELS_CONFIG_PATH: str = "config/models.yaml"
    ROUTING_CONFIG_PATH: str = "config/routing.yaml"
    LLM_REQUEST_TIMEOUT: int = 30


@lru_cache
def get_settings() -> Settings:
    return Settings()
