from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class ModelConfig:
    name: str
    provider: str
    display_name: str
    cost_per_million_input: float
    cost_per_million_output: float
    context_window: int
    strengths: list[str] = field(default_factory=list)
    available: bool = True


@dataclass
class RouteConfig:
    primary: str
    fallback: str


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
                    display_name=cfg.get("display_name", name),
                    cost_per_million_input=cfg.get("cost_per_million_input", 0),
                    cost_per_million_output=cfg.get("cost_per_million_output", 0),
                    context_window=cfg.get("context_window", 4096),
                    strengths=cfg.get("strengths", []),
                    available=cfg.get("available", True),
                )

        routing_file = Path(self.routing_path)
        if routing_file.exists():
            data = yaml.safe_load(routing_file.read_text())
            for query_type, cfg in (data.get("routing") or {}).items():
                self.routes[query_type] = RouteConfig(
                    primary=cfg["primary"],
                    fallback=cfg["fallback"],
                )

    def get_model(self, name: str) -> ModelConfig | None:
        return self.models.get(name)

    def get_model_for_query(
        self, query_type: str
    ) -> tuple[ModelConfig, ModelConfig]:
        route = self.routes.get(query_type) or self.routes.get("default")
        if not route:
            fallback_name = next(iter(self.models), "llama3.2")
            route = RouteConfig(primary=fallback_name, fallback=fallback_name)

        primary = self.models.get(route.primary)
        fallback = self.models.get(route.fallback)

        if not primary:
            primary = next(
                (m for m in self.models.values() if m.available), None
            )
        if not fallback:
            fallback = primary

        return primary, fallback

    def get_available_models(self) -> list[ModelConfig]:
        return [m for m in self.models.values() if m.available]

    def to_dict(self) -> list[dict]:
        return [
            {
                "name": m.name,
                "provider": m.provider,
                "display_name": m.display_name,
                "context_window": m.context_window,
                "strengths": m.strengths,
                "available": m.available,
            }
            for m in self.models.values()
        ]

    def routes_to_dict(self) -> dict:
        return {
            qt: {"primary": r.primary, "fallback": r.fallback}
            for qt, r in self.routes.items()
        }
