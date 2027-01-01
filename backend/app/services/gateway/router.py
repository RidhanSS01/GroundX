"""Routing v2 — candidate chain filtering, ordering, and selection.

Selection algorithm per request:
1. Get query type's candidate list from routing.yaml
2. Filter out candidates whose provider is disabled, circuit is OPEN,
   or context window is too small
3. Order: 'ordered' keeps YAML order; 'fastest' sorts by EWMA TTFT
4. Return ordered list for the gateway to try

Quota checking moved to the orchestrator so it happens just-in-time
per attempt (needed for per-model TPM reservation).
"""
import logging

from app.adapters import ProviderRegistry
from app.services.gateway.circuit_breaker import CircuitBreaker
from app.services.registry import ModelConfig, ModelRegistry

logger = logging.getLogger(__name__)


class Router:
    def __init__(
        self,
        model_registry: ModelRegistry,
        provider_registry: ProviderRegistry,
        circuit_breaker: CircuitBreaker,
        quota_tracker=None,
        ewma_tracker=None,
    ):
        self.models = model_registry
        self.providers = provider_registry
        self.breaker = circuit_breaker
        self.quota = quota_tracker
        self.ewma = ewma_tracker

    async def select_candidates(
        self,
        query_type: str,
        estimated_tokens: int = 0,
    ) -> tuple[list[ModelConfig], list[dict]]:
        """Returns (ordered candidates, skipped reasons)."""
        policy, candidate_names = self.models.get_candidates(query_type)
        candidates = []
        skipped = []

        for name in candidate_names:
            model = self.models.get_model(name)
            if not model:
                skipped.append({"model": name, "reason": "model_not_found"})
                continue

            if not model.available:
                skipped.append({"model": name, "reason": "model_disabled"})
                continue

            if not self.providers.is_enabled(model.provider):
                cfg = self.providers.providers.get(model.provider)
                reason = cfg.disabled_reason if cfg else "unknown"
                skipped.append({"model": name, "reason": f"provider_disabled ({reason})"})
                continue

            if not self.breaker.may_attempt(model.provider):
                skipped.append({"model": name, "reason": "circuit_open"})
                continue

            if estimated_tokens > 0:
                if estimated_tokens + model.max_output_tokens > model.context_window:
                    skipped.append({"model": name, "reason": "context_window_exceeded"})
                    continue

            candidates.append(model)

        if policy == "fastest" and self.ewma and len(candidates) > 1:
            candidates.sort(key=lambda m: self.ewma.get_ttft(m.name))

        return candidates, skipped
