"""Provider registry — loads providers.yaml, creates adapters, tracks enabled state."""
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.adapters.anthropic import AnthropicAdapter
from app.adapters.base import BaseLLMAdapter
from app.adapters.fake import FakeAdapter
from app.adapters.openai_compatible import OpenAICompatibleAdapter, ProviderTimeouts

logger = logging.getLogger(__name__)


@dataclass
class ProviderConfig:
    name: str
    adapter_type: str
    base_url: str
    api_key_env: str | None
    timeouts: ProviderTimeouts
    limits: dict
    extra_headers: dict = field(default_factory=dict)
    data_used_for_training: bool = False
    enabled: bool = True
    disabled_reason: str = ""
    daily_reset_tz: str = "UTC"
    ratelimit_headers: str = "openai_style"
    stream_usage: bool = True


class ProviderRegistry:
    def __init__(self):
        self.providers: dict[str, ProviderConfig] = {}
        self.adapters: dict[str, BaseLLMAdapter] = {}

    def load(self, providers_path: str, settings=None) -> None:
        self.providers = {}
        self.adapters = {}

        path = Path(providers_path)
        if not path.exists():
            logger.warning("providers.yaml not found at %s", providers_path)
            return

        fake_mode = bool(settings and getattr(settings, "LLM_MODE", "real") == "fake")
        if fake_mode and getattr(settings, "ENV", "dev").lower() in ("prod", "production"):
            raise RuntimeError("LLM_MODE=fake is not allowed when ENV=prod")
        if fake_mode:
            logger.warning("LLM_MODE=fake: every provider is replaced by the deterministic fake adapter")

        data = yaml.safe_load(path.read_text())
        for name, cfg in (data.get("providers") or {}).items():
            base_url = cfg.get("base_url", "")
            if settings and "${OLLAMA_BASE_URL}" in base_url:
                base_url = base_url.replace(
                    "${OLLAMA_BASE_URL}", settings.OLLAMA_BASE_URL,
                )

            timeouts_raw = cfg.get("timeouts", {})
            timeouts = ProviderTimeouts(
                connect_s=timeouts_raw.get("connect_s", 5.0),
                first_token_s=timeouts_raw.get("first_token_s", 15.0),
                total_s=timeouts_raw.get("total_s", 60.0),
            )

            api_key_env = cfg.get("api_key_env")
            api_key = ""
            enabled = True
            disabled_reason = ""

            if api_key_env and not fake_mode:        # the fake adapter needs no key
                api_key = os.environ.get(api_key_env, "")
                if not api_key and settings:
                    api_key = getattr(settings, api_key_env, "")
                if not api_key:
                    enabled = False
                    disabled_reason = f"no API key ({api_key_env} not set)"

            provider_cfg = ProviderConfig(
                name=name,
                adapter_type=cfg.get("adapter", "openai_compatible"),
                base_url=base_url,
                api_key_env=api_key_env,
                timeouts=timeouts,
                limits=cfg.get("limits", {}),
                extra_headers=cfg.get("extra_headers", {}),
                data_used_for_training=cfg.get("data_used_for_training", False),
                enabled=enabled,
                disabled_reason=disabled_reason,
                daily_reset_tz=cfg.get("daily_reset_tz", "UTC"),
                ratelimit_headers=cfg.get("ratelimit_headers", "openai_style"),
                stream_usage=bool(cfg.get("stream_usage", True)),
            )
            self.providers[name] = provider_cfg

            if fake_mode:
                adapter = FakeAdapter(name, delay_ms=getattr(settings, "FAKE_LLM_DELAY_MS", 0))
            elif provider_cfg.adapter_type == "anthropic":
                adapter = AnthropicAdapter(api_key=api_key)
                adapter.provider_name = name
            else:
                adapter = OpenAICompatibleAdapter(
                    provider_name=name,
                    base_url=base_url,
                    api_key=api_key,
                    timeouts=timeouts,
                    extra_headers=provider_cfg.extra_headers,
                    ratelimit_header_style=provider_cfg.ratelimit_headers,
                    stream_usage=provider_cfg.stream_usage,
                )

            self.adapters[name] = adapter

            if enabled:
                logger.info("Provider %s enabled", name)
            else:
                logger.info("Provider %s disabled: %s", name, disabled_reason)

    async def aclose(self) -> None:
        """Close every provider's shared HTTP client (shutdown)."""
        await close_adapters(list(self.adapters.values()))

    def get_adapter(self, provider: str) -> BaseLLMAdapter:
        adapter = self.adapters.get(provider)
        if not adapter:
            raise ValueError(f"Unknown provider: {provider}")
        return adapter

    def is_enabled(self, provider: str) -> bool:
        cfg = self.providers.get(provider)
        return cfg.enabled if cfg else False

    def disable(self, provider: str, reason: str) -> None:
        cfg = self.providers.get(provider)
        if cfg:
            cfg.enabled = False
            cfg.disabled_reason = reason
            logger.warning("Provider %s disabled: %s", provider, reason)

    def enable(self, provider: str) -> None:
        cfg = self.providers.get(provider)
        if cfg:
            cfg.enabled = True
            cfg.disabled_reason = ""

    def get_limits(self, provider: str) -> dict:
        cfg = self.providers.get(provider)
        return cfg.limits if cfg else {}

    def get_daily_reset_tz(self, provider: str) -> str:
        cfg = self.providers.get(provider)
        return cfg.daily_reset_tz if cfg else "UTC"

    def get_ratelimit_headers(self, provider: str) -> str:
        cfg = self.providers.get(provider)
        return cfg.ratelimit_headers if cfg else "openai_style"

    def to_dict(self) -> list[dict]:
        result = []
        for name, cfg in self.providers.items():
            result.append({
                "provider": name,
                "enabled": cfg.enabled,
                "disabled_reason": cfg.disabled_reason,
                "limits": cfg.limits,
                "data_used_for_training": cfg.data_used_for_training,
            })
        return result


async def close_adapters(adapters) -> None:
    for adapter in adapters:
        try:
            await adapter.aclose()
        except Exception:
            logger.warning("Closing the HTTP client of %s failed", getattr(adapter, "provider_name", "?"), exc_info=True)


_registry = ProviderRegistry()


def init_adapters(providers_path: str | None = None, settings=None) -> ProviderRegistry:
    from app.core.config import get_settings
    if settings is None:
        settings = get_settings()
    if providers_path is None:
        project_root = Path(__file__).resolve().parent.parent.parent.parent
        providers_path = str(project_root / settings.PROVIDERS_CONFIG_PATH)
    _registry.load(providers_path, settings)
    return _registry


def get_adapter(provider: str) -> BaseLLMAdapter:
    return _registry.get_adapter(provider)


def get_provider_registry() -> ProviderRegistry:
    return _registry
