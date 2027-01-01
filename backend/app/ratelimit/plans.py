from dataclasses import dataclass, field

import yaml


@dataclass(frozen=True)
class PlanLimits:
    unlimited: bool = False
    bucket_capacity: int = 0
    refill_per_minute: float = 0.0
    daily_units: int = 0
    max_concurrent_streams: int = 0
    voice_seconds_daily: int = 0

    @property
    def refill_per_second(self) -> float:
        return self.refill_per_minute / 60.0


@dataclass
class Plans:
    costs: dict
    plans: dict[str, PlanLimits]
    guest_ip_daily_units: int = 0
    guest_ip_voice_seconds_daily: int = 0
    concurrency_stale_s: int = 300
    usage_history_days: int = 7
    edge: dict = field(default_factory=dict)

    @property
    def counter_retention_s(self) -> int:
        """How long a daily counter lives after its day ends: history_days + 1 whole days."""
        return (self.usage_history_days + 1) * 86400

    def for_plan(self, name: str) -> PlanLimits:
        return self.plans.get(name) or self.plans["free"]

    def cost(self, kind: str, hyde: bool = False, rewrite: bool = False) -> int:
        return (
            int(self.costs[kind])
            + (int(self.costs["hyde_extra"]) if hyde else 0)
            + (int(self.costs.get("rewrite", 0)) if rewrite else 0)
        )


def load_plans(path: str) -> Plans:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    plans = {}
    for name, cfg in raw["plans"].items():
        plans[name] = PlanLimits(
            unlimited=bool(cfg.get("unlimited", False)),
            bucket_capacity=int(cfg.get("bucket_capacity", 0)),
            refill_per_minute=float(cfg.get("refill_per_minute", 0)),
            daily_units=int(cfg.get("daily_units", 0)),
            max_concurrent_streams=int(cfg.get("max_concurrent_streams", 0)),
            voice_seconds_daily=int(cfg.get("voice_seconds_daily", 0)),
        )
    if "free" not in plans:
        raise ValueError("plans.yaml must define a 'free' plan")
    return Plans(
        costs=raw["costs"], plans=plans,
        guest_ip_daily_units=int(raw.get("guest_ip_daily_units", 0)),
        guest_ip_voice_seconds_daily=int(raw.get("guest_ip_voice_seconds_daily", 0)),
        concurrency_stale_s=int(raw.get("concurrency_stale_s", 300)),
        usage_history_days=int(raw.get("usage_history_days", 7)),
        edge=raw.get("edge", {}),
    )
