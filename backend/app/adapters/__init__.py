from app.adapters.anthropic import AnthropicAdapter
from app.adapters.base import BaseLLMAdapter
from app.adapters.ollama import OllamaAdapter
from app.adapters.openai import OpenAIAdapter
from app.core.config import get_settings

_adapters: dict[str, BaseLLMAdapter] = {}


def init_adapters() -> dict[str, BaseLLMAdapter]:
    global _adapters
    settings = get_settings()
    _adapters = {
        "ollama": OllamaAdapter(base_url="http://localhost:11434"),
        "openai": OpenAIAdapter(api_key=settings.OPENAI_API_KEY),
        "anthropic": AnthropicAdapter(api_key=settings.ANTHROPIC_API_KEY),
    }
    return _adapters


def get_adapter(provider: str) -> BaseLLMAdapter:
    if not _adapters:
        init_adapters()
    adapter = _adapters.get(provider)
    if not adapter:
        raise ValueError(f"Unknown provider: {provider}")
    return adapter
