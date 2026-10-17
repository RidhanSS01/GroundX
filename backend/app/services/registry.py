from dataclasses import dataclass, field
from pathlib import Path

import yaml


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


@dataclass
class RouteConfig:
    policy: str = "ordered"
    candidates: list[str] = field(default_factory=list)
    max_output_tokens: int = 1024
    primary: str = ""
    fallback: str = ""


class ModelRegistry:
    def __init__(self, models_path: str, routing_path: str):
        self.models_path = models_path
        self.routing_path = routing_path
        self.models: dict[str, ModelConfig] = {}
        self.routes: dict[str, RouteConfig] = {}
        self.reload()

    def reload(self) -> None:
        self.models = {}
        self.routes = {}

        models_file = Path(self.models_path)
        if models_file.exists():
            data = yaml.safe_load(models_file.read_text())
            for name, cfg in (data.get("models") or {}).items():
                self.models[name] = ModelConfig(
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
                )

        routing_file = Path(self.routing_path)
        if routing_file.exists():
            data = yaml.safe_load(routing_file.read_text())
            for query_type, cfg in (data.get("routing") or {}).items():
                if "candidates" in cfg:
                    self.routes[query_type] = RouteConfig(
                        policy=cfg.get("policy", "ordered"),
                        candidates=cfg["candidates"],
                        max_output_tokens=cfg.get("max_output_tokens", 1024),
                    )
                else:
                    self.routes[query_type] = RouteConfig(
                        policy="ordered",
                        candidates=[cfg["primary"], cfg["fallback"]],
                        max_output_tokens=cfg.get("max_output_tokens", 1024),
                        primary=cfg["primary"],
                        fallback=cfg["fallback"],
                    )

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
            }
            for m in self.models.values()
        ]

    def routes_to_dict(self) -> dict:
        return {
            qt: {"policy": r.policy, "candidates": r.candidates}
            for qt, r in self.routes.items()
        }
