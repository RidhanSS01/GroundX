import logging
from dataclasses import dataclass, field
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)


@dataclass
class ModelConfig:
    name: str
    provider: str
    model_id: str
    display_name: str
    tier: str = "medium"
    context_window: int = 4096
    max_output_tokens: int = 2048
    cost_per_million_input: float = 0.0
    cost_per_million_output: float = 0.0
    supports_streaming: bool = True
    strengths: list[str] = field(default_factory=list)
    available: bool = True
    limits: dict = field(default_factory=dict)
    reasoning: dict = field(default_factory=dict)
    allowed_efforts: list[str] = field(default_factory=list)
    reasoning_headroom: int = 0
    system_prompt_mode: str = "system"


@dataclass
class RouteConfig:
    policy: str = "ordered"
    candidates: list[str] = field(default_factory=list)
    max_output_tokens: int = 1024
    reasoning_effort_override: str | None = None
    temperature: float | None = None
    primary: str = ""
    fallback: str = ""


class ModelRegistry:
    def __init__(self, models_path: str, routing_path: str):
        self.models_path = models_path
        self.routing_path = routing_path
        self.models: dict[str, ModelConfig] = {}
        self.routes: dict[str, RouteConfig] = {}
        self.reload()

    def reload(self) -> bool:
        new_models: dict[str, ModelConfig] = {}
        new_routes: dict[str, RouteConfig] = {}

        models_file = Path(self.models_path)
        if models_file.exists():
            data = yaml.safe_load(models_file.read_text())
            for name, cfg in (data.get("models") or {}).items():
                reasoning_raw = cfg.get("reasoning", {})
                if reasoning_raw.get("include_reasoning") is not None and reasoning_raw.get("format"):
                    logger.error(
                        "Model %s: include_reasoning and format are mutually exclusive; disabling",
                        name,
                    )
                    continue

                allowed_efforts = reasoning_raw.get("allowed_efforts", [])
                reasoning = {k: v for k, v in reasoning_raw.items() if k != "allowed_efforts"}

                new_models[name] = ModelConfig(
                    name=name,
                    provider=cfg["provider"],
                    model_id=cfg.get("model_id", name),
                    display_name=cfg.get("display_name", name),
                    tier=cfg.get("tier", "medium"),
                    context_window=cfg.get("context_window", 4096),
                    max_output_tokens=cfg.get("max_output_tokens", 2048),
                    cost_per_million_input=cfg.get("cost_per_million_input", 0),
                    cost_per_million_output=cfg.get("cost_per_million_output", 0),
                    supports_streaming=cfg.get("supports_streaming", True),
                    strengths=cfg.get("strengths", []),
                    available=cfg.get("available", True),
                    limits=cfg.get("limits", {}),
                    reasoning=reasoning,
                    allowed_efforts=allowed_efforts,
                    reasoning_headroom=cfg.get("reasoning_headroom", 0),
                    system_prompt_mode=cfg.get("system_prompt_mode", "system"),
                )

        routing_file = Path(self.routing_path)
        if routing_file.exists():
            data = yaml.safe_load(routing_file.read_text())
            for query_type, cfg in (data.get("routing") or {}).items():
                if "candidates" in cfg:
                    new_routes[query_type] = RouteConfig(
                        policy=cfg.get("policy", "ordered"),
                        candidates=cfg["candidates"],
                        max_output_tokens=cfg.get("max_output_tokens", 1024),
                        reasoning_effort_override=cfg.get("reasoning_effort_override"),
                        temperature=cfg.get("temperature"),
                    )
                else:
                    new_routes[query_type] = RouteConfig(
                        policy="ordered",
                        candidates=[cfg["primary"], cfg["fallback"]],
                        max_output_tokens=cfg.get("max_output_tokens", 1024),
                        reasoning_effort_override=cfg.get("reasoning_effort_override"),
                        primary=cfg["primary"],
                        fallback=cfg["fallback"],
                    )

        errors = self._validate(new_models, new_routes)
        if errors:
            for err in errors:
                logger.error(err)
            return False

        self.models = new_models
        self.routes = new_routes
        return True

    @staticmethod
    def _validate(
        models: dict[str, "ModelConfig"],
        routes: dict[str, "RouteConfig"],
    ) -> list[str]:
        errors: list[str] = []
        from app.adapters.think_filter import validate_tags

        for name, model in models.items():
            if model.reasoning and "inline_tags" in model.reasoning:
                try:
                    validate_tags(model.reasoning["inline_tags"])
                except ValueError as exc:
                    errors.append(f"Model '{name}': {exc}")
            if model.reasoning and model.allowed_efforts:
                effort = model.reasoning.get("effort")
                if effort and effort not in model.allowed_efforts:
                    errors.append(
                        f"Model '{name}': default effort '{effort}' "
                        f"not in allowed_efforts {model.allowed_efforts}"
                    )
        for route_name, route in routes.items():
            override = route.reasoning_effort_override
            if override is None or override == "minimum":
                continue
            for candidate_name in route.candidates:
                model = models.get(candidate_name)
                if not model or not model.reasoning:
                    continue
                if model.allowed_efforts and override not in model.allowed_efforts:
                    errors.append(
                        f"Route '{route_name}', model '{candidate_name}': "
                        f"override '{override}' not in allowed_efforts "
                        f"{model.allowed_efforts}"
                    )
        return errors

    def get_model(self, name: str) -> ModelConfig | None:
        return self.models.get(name)

    def get_candidates(self, query_type: str) -> tuple[str, list[str]]:
        route = self.routes.get(query_type) or self.routes.get("default")
        if not route:
            names = list(self.models.keys())
            return "ordered", names[:3] if names else []
        return route.policy, list(route.candidates)

    def get_route_max_output(self, query_type: str) -> int:
        route = self.routes.get(query_type) or self.routes.get("default")
        return route.max_output_tokens if route else 1024

    def get_route_temperature(self, query_type: str) -> float | None:
        route = self.routes.get(query_type) or self.routes.get("default")
        return route.temperature if route else None

    def get_reasoning_effort_override(self, query_type: str) -> str | None:
        route = self.routes.get(query_type) or self.routes.get("default")
        return route.reasoning_effort_override if route else None

    def get_model_for_query(
        self, query_type: str
    ) -> tuple[ModelConfig | None, ModelConfig | None]:
        """Legacy API — returns (primary, fallback) from the candidate list."""
        _, candidates = self.get_candidates(query_type)
        primary = None
        fallback = None
        for cname in candidates:
            m = self.models.get(cname)
            if not m:
                continue
            if primary is None:
                primary = m
            elif fallback is None:
                fallback = m
                break
        if fallback is None:
            fallback = primary
        return primary, fallback

    def disable_model(self, name: str, reason: str) -> None:
        model = self.models.get(name)
        if model:
            model.available = False
            logger.error("Model %s disabled: %s", name, reason)

    def get_available_models(self) -> list[ModelConfig]:
        return [m for m in self.models.values() if m.available]

    def to_dict(self) -> list[dict]:
        return [
            {
                "name": m.name,
                "provider": m.provider,
                "model_id": m.model_id,
                "display_name": m.display_name,
                "tier": m.tier,
                "context_window": m.context_window,
                "max_output_tokens": m.max_output_tokens,
                "supports_streaming": m.supports_streaming,
                "available": m.available,
                "limits": dict(m.limits or {}),
            }
            for m in self.models.values()
        ]

    def routes_to_dict(self) -> dict:
        return {
            qt: {"policy": r.policy, "candidates": r.candidates}
            for qt, r in self.routes.items()
        }
