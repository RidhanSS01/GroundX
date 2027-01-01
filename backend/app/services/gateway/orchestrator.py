"""Gateway orchestrator — resilient multi-provider routing with quota integration.

Handles candidate iteration, per-model quota reservation (RPM+RPD+TPM+TPD),
retry with backoff, circuit breaker recording, rate-limit header sync,
AuthError auto-disable, deadline budget, and safe streaming fallback.
"""
import asyncio
import logging
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import datetime, timezone

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.adapters import get_adapter, get_provider_registry
from app.adapters.base import LLMResponse
from app.adapters.errors import (
    AuthError,
    BadRequestError,
    LLMAdapterError,
    ModelNotFoundError,
    RateLimitedError,
)
from app.services.classifier import Classification, classify_query
from app.services.gateway.circuit_breaker import CircuitBreaker
from app.services.gateway.retry import is_permanent, is_retryable, retry_once
from app.services.gateway.router import Router
from app.services.registry import ModelRegistry

logger = logging.getLogger(__name__)

USAGE_COLLECTION = "llm_usage_log"


class GatewayError(Exception):
    def __init__(self, message: str = "All models failed", attempts: list | None = None):
        super().__init__(message)
        self.attempts = attempts or []


class EmptyResponseError(LLMAdapterError):
    pass


def _build_reasoning_kwargs(model, effort_override: str | None) -> dict:
    reasoning = getattr(model, "reasoning", {})
    if not reasoning:
        return {}
    result = dict(reasoning)
    if effort_override is not None:
        if effort_override == "minimum":
            allowed = getattr(model, "allowed_efforts", [])
            if allowed:
                result["effort"] = allowed[0]
        else:
            result["effort"] = effort_override
    return result


class EWMATracker:
    def __init__(self, alpha: float = 0.2):
        self.alpha = alpha
        self._ttft: dict[str, float] = {}
        self._latency: dict[str, float] = {}

    def record(self, model: str, ttft_ms: float | None, latency_ms: float) -> None:
        if ttft_ms is not None:
            if model in self._ttft:
                self._ttft[model] = self.alpha * ttft_ms + (1 - self.alpha) * self._ttft[model]
            else:
                self._ttft[model] = ttft_ms
        if model in self._latency:
            self._latency[model] = self.alpha * latency_ms + (1 - self.alpha) * self._latency[model]
        else:
            self._latency[model] = latency_ms

    def get_ttft(self, model: str) -> float:
        return self._ttft.get(model, 0.0)

    def get_latency(self, model: str) -> float:
        return self._latency.get(model, 0.0)

    def to_dict(self) -> dict:
        return {
            "ttft": dict(self._ttft),
            "latency": dict(self._latency),
        }


async def _log_gateway_call(
    db: AsyncIOMotorDatabase,
    query_type: str,
    policy: str,
    skipped: list[dict],
    attempts: list[dict],
    final_model: str | None,
    was_fallback: bool,
    cost: float,
    total_ms: int,
) -> None:
    try:
        await db[USAGE_COLLECTION].insert_one({
            "timestamp": datetime.now(timezone.utc),
            "query_type": query_type,
            "policy": policy,
            "skipped": skipped,
            "attempts": attempts,
            "final_model": final_model,
            "model": final_model,
            "provider": attempts[-1]["provider"] if attempts else None,
            "was_fallback": was_fallback,
            "cost": cost,
            "total_ms": total_ms,
            "input_tokens": attempts[-1].get("input_tokens", 0) if attempts else 0,
            "output_tokens": attempts[-1].get("output_tokens", 0) if attempts else 0,
            "latency_ms": total_ms,
            "cache_hit": False,
        })
    except Exception:
        logger.warning("Failed to log gateway call", exc_info=True)


def _estimate_input_tokens(messages: list[dict]) -> int:
    text = " ".join(m.get("content", "") for m in messages)
    return max(1, len(text) // 4)


async def gateway_complete(
    messages: list[dict],
    registry: ModelRegistry,
    db: AsyncIOMotorDatabase,
    query_text: str = "",
    query_type: str | None = None,
    router: Router | None = None,
    ewma: EWMATracker | None = None,
    deadline_s: float = 45.0,
    retry_base_s: float = 0.5,
    retry_cap_s: float = 4.0,
    trace: dict | None = None,
) -> tuple[LLMResponse, Classification]:
    t0 = time.perf_counter()
    classification = classify_query(query_text) if not query_type else Classification(
        query_type=query_type, matched_rule="explicit", confidence="high",
    )

    if router is None:
        primary, fallback = registry.get_model_for_query(classification.query_type)
        candidates_list = [m for m in [primary, fallback] if m]
        skipped: list[dict] = []
        policy = "ordered"
    else:
        candidates_list, skipped = await router.select_candidates(
            classification.query_type,
        )
        policy = registry.get_candidates(classification.query_type)[0]

    attempts: list[dict] = []
    if trace is not None:
        trace["attempts"] = attempts
        trace["skipped"] = skipped
        trace["was_fallback"] = False
    provider_registry = get_provider_registry()
    max_output = registry.get_route_max_output(classification.query_type)
    effort_override = registry.get_reasoning_effort_override(classification.query_type)
    temp_getter = getattr(registry, "get_route_temperature", None)
    route_temperature = temp_getter(classification.query_type) if temp_getter else None
    temp_kwargs = {} if route_temperature is None else {"temperature": route_temperature}
    est_input = _estimate_input_tokens(messages)

    for idx, model in enumerate(candidates_list):
        remaining = deadline_s - (time.perf_counter() - t0)
        if remaining < 2.0:
            break

        if router and not router.breaker.acquire_attempt(model.provider):
            skipped.append({"model": model.name, "reason": "circuit_opened_mid_request"})
            continue

        # TPM reservation includes reasoning headroom for reasoning models
        headroom = getattr(model, "reasoning_headroom", 0)
        est_tokens = est_input + max_output + headroom

        request_id = str(uuid.uuid4())

        if router and router.quota:
            prov_limits = provider_registry.get_limits(model.provider)
            model_limits = model.limits
            daily_tz = provider_registry.get_daily_reset_tz(model.provider)
            allowed, reason = await router.quota.try_acquire(
                provider=model.provider,
                model_key=model.name,
                provider_limits=prov_limits,
                model_limits=model_limits,
                estimated_tokens=est_tokens,
                request_id=request_id,
                daily_reset_tz=daily_tz,
            )
            if not allowed:
                skipped.append({"model": model.name, "reason": reason})
                continue

        adapter = get_adapter(model.provider)
        model_id = model.model_id if hasattr(model, "model_id") else model.name
        attempt_t0 = time.perf_counter()

        reasoning = _build_reasoning_kwargs(model, effort_override)
        system_prompt_mode = getattr(model, "system_prompt_mode", "system")

        for retry_num in range(2):
            if retry_num > 0 and router and not router.breaker.acquire_attempt(model.provider):
                break
            try:
                response = await adapter.complete(
                    messages, model_id, timeout=min(remaining, 60),
                    reasoning=reasoning, system_prompt_mode=system_prompt_mode,
                    max_tokens=max_output, **temp_kwargs,
                )

                if not response.text.strip():
                    raise EmptyResponseError("Model returned empty answer")

                attempt_ms = round((time.perf_counter() - attempt_t0) * 1000)
                attempts.append({
                    "model": model.name,
                    "provider": model.provider,
                    "outcome": "success",
                    "latency_ms": attempt_ms,
                    "input_tokens": response.input_tokens,
                    "output_tokens": response.output_tokens,
                    "tokens_estimated": response.tokens_estimated,
                    "reasoning_tokens": response.reasoning_tokens,
                })

                if router:
                    router.breaker.record_success(model.provider)
                if ewma:
                    ewma.record(model.name, response.ttft_ms, attempt_ms)

                actual_tokens = response.input_tokens + response.output_tokens + response.reasoning_tokens
                if router and router.quota:
                    await router.quota.reconcile_tokens(
                        provider=model.provider, model_key=model.name,
                        request_id=request_id,
                        reserved_tokens=est_tokens, actual_tokens=actual_tokens,
                        daily_reset_tz=provider_registry.get_daily_reset_tz(model.provider),
                    )

                if response.rate_limit_info and router and router.quota:
                    ri = response.rate_limit_info
                    if ri.remaining_requests is not None and ri.remaining_requests <= 0:
                        reset = ri.reset_requests_s or 60
                        scope_key = model.name if ri.requests_scope == "day" else None
                        await router.quota.mark_blocked(
                            model.provider, time.time() + reset,
                            model_key=scope_key,
                        )

                total_ms = round((time.perf_counter() - t0) * 1000)
                asyncio.create_task(_log_gateway_call(
                    db, classification.query_type, policy, skipped,
                    attempts, model.name, idx > 0, response.cost, total_ms,
                ))

                if trace is not None:
                    trace["was_fallback"] = idx > 0
                return response, classification

            except Exception as exc:
                attempt_ms = round((time.perf_counter() - attempt_t0) * 1000)
                outcome = type(exc).__name__
                attempt_record = {
                    "model": model.name,
                    "provider": model.provider,
                    "outcome": outcome,
                    "latency_ms": attempt_ms,
                }
                if isinstance(exc, BadRequestError):
                    attempt_record["error_message"] = str(exc)[:300]
                if isinstance(exc, RateLimitedError) and exc.retry_after_s:
                    attempt_record["retry_after_s"] = exc.retry_after_s

                if isinstance(exc, AuthError):
                    provider_registry.disable(model.provider, "auth_error")

                if isinstance(exc, ModelNotFoundError):
                    registry.disable_model(model.name, f"404: {exc}")

                if router:
                    router.breaker.record_failure(model.provider, exc)

                if isinstance(exc, RateLimitedError) and router and router.quota:
                    block_s = exc.retry_after_s or 60
                    if exc.scope == "day":
                        block_s = max(block_s, 3600)
                    scope_model = model.name if exc.scope != "day" else None
                    await router.quota.mark_blocked(
                        model.provider, time.time() + block_s,
                        model_key=scope_model,
                    )

                if retry_num == 0:
                    remaining = deadline_s - (time.perf_counter() - t0)
                    should_retry = await retry_once(
                        exc, retry_num, remaining, retry_base_s, retry_cap_s,
                    )
                    if should_retry:
                        attempt_record["retried"] = True
                        attempts.append(attempt_record)
                        continue

                attempts.append(attempt_record)

                if router and router.quota:
                    await router.quota.release_tokens(
                        provider=model.provider, model_key=model.name,
                        request_id=request_id, reserved_tokens=est_tokens,
                    )

                logger.warning(
                    "Model %s (%s) failed: %s", model.name, model.provider, exc,
                )
                break

    total_ms = round((time.perf_counter() - t0) * 1000)
    asyncio.create_task(_log_gateway_call(
        db, classification.query_type, policy, skipped,
        attempts, None, False, 0.0, total_ms,
    ))
    raise GatewayError("All models failed", attempts=attempts)


async def gateway_stream(
    messages: list[dict],
    registry: ModelRegistry,
    db: AsyncIOMotorDatabase,
    query_text: str = "",
    query_type: str | None = None,
    router: Router | None = None,
    ewma: EWMATracker | None = None,
    deadline_s: float = 45.0,
    retry_base_s: float = 0.5,
    retry_cap_s: float = 4.0,
    trace: dict | None = None,
) -> tuple[AsyncGenerator[str, None], Classification, str, str]:
    t0 = time.perf_counter()
    classification = classify_query(query_text) if not query_type else Classification(
        query_type=query_type, matched_rule="explicit", confidence="high",
    )

    if router is None:
        primary, fallback = registry.get_model_for_query(classification.query_type)
        candidates_list = [m for m in [primary, fallback] if m]
        skipped: list[dict] = []
        policy = "ordered"
    else:
        candidates_list, skipped = await router.select_candidates(
            classification.query_type,
        )
        policy = registry.get_candidates(classification.query_type)[0]

    attempts: list[dict] = []
    if trace is not None:
        trace["attempts"] = attempts
        trace["skipped"] = skipped
        trace["was_fallback"] = False
    provider_registry = get_provider_registry()
    max_output = registry.get_route_max_output(classification.query_type)
    effort_override = registry.get_reasoning_effort_override(classification.query_type)
    temp_getter = getattr(registry, "get_route_temperature", None)
    route_temperature = temp_getter(classification.query_type) if temp_getter else None
    temp_kwargs = {} if route_temperature is None else {"temperature": route_temperature}
    est_input = _estimate_input_tokens(messages)

    last_error = None
    for idx, model in enumerate(candidates_list):
        remaining = deadline_s - (time.perf_counter() - t0)
        if remaining < 2.0:
            break

        if router and not router.breaker.acquire_attempt(model.provider):
            skipped.append({"model": model.name, "reason": "circuit_opened_mid_request"})
            continue

        headroom = getattr(model, "reasoning_headroom", 0)
        est_tokens = est_input + max_output + headroom
        request_id = str(uuid.uuid4())

        if router and router.quota:
            prov_limits = provider_registry.get_limits(model.provider)
            model_limits = model.limits
            daily_tz = provider_registry.get_daily_reset_tz(model.provider)
            allowed, reason = await router.quota.try_acquire(
                provider=model.provider,
                model_key=model.name,
                provider_limits=prov_limits,
                model_limits=model_limits,
                estimated_tokens=est_tokens,
                request_id=request_id,
                daily_reset_tz=daily_tz,
            )
            if not allowed:
                skipped.append({"model": model.name, "reason": reason})
                continue

        adapter = get_adapter(model.provider)
        model_id = model.model_id if hasattr(model, "model_id") else model.name
        attempt_t0 = time.perf_counter()

        reasoning = _build_reasoning_kwargs(model, effort_override)
        system_prompt_mode = getattr(model, "system_prompt_mode", "system")

        try:
            stream_usage: dict = {}
            token_gen = adapter.stream(
                messages, model_id, timeout=min(remaining, 60),
                reasoning=reasoning, system_prompt_mode=system_prompt_mode,
                max_tokens=max_output, usage_out=stream_usage, **temp_kwargs,
            )

            first_token = None
            peek_t0 = time.perf_counter()
            try:
                first_token = await token_gen.__anext__()
            except StopAsyncIteration:
                raise EmptyResponseError("Stream produced no visible tokens")

            if first_token is None:
                raise EmptyResponseError("Stream produced no visible tokens")

            ttft_ms = round((time.perf_counter() - peek_t0) * 1000)

            async def safe_stream(
                first=first_token,
                gen=token_gen,
                m=model,
                cls=classification,
                att_idx=idx,
                _attempts=attempts,
                _skipped=skipped,
                _ttft_ms=ttft_ms,
                _usage=stream_usage,
                _est_in=est_input,
            ):
                full_tokens = []

                if first is not None:
                    full_tokens.append(first)
                    yield first

                try:
                    async for token in gen:
                        full_tokens.append(token)
                        yield token
                except Exception as stream_exc:
                    if full_tokens:
                        logger.error(
                            "Stream interrupted after tokens sent from %s: %s",
                            m.name, stream_exc,
                        )
                    # Callers must see the failure: swallowing it makes a truncated
                    # answer look complete (and it gets cached).
                    raise

                stream_ms = round((time.perf_counter() - peek_t0) * 1000)
                text = "".join(full_tokens)
                reported = bool(_usage.get("output_tokens") or _usage.get("input_tokens"))
                if reported:
                    in_tok = _usage.get("input_tokens", 0)
                    out_tok = _usage.get("output_tokens", 0)
                    reasoning_tok = _usage.get("reasoning_tokens", 0)
                else:
                    in_tok, out_tok, reasoning_tok = _est_in, max(1, len(text) // 4), 0

                _attempts.append({
                    "model": m.name,
                    "provider": m.provider,
                    "outcome": "success",
                    "ttft_ms": _ttft_ms,
                    "latency_ms": stream_ms,
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                    "reasoning_tokens": reasoning_tok,
                    "tokens_estimated": not reported,
                })

                if router:
                    router.breaker.record_success(m.provider)
                if ewma:
                    ewma.record(m.name, _ttft_ms, stream_ms)

                total_ms = round((time.perf_counter() - t0) * 1000)
                asyncio.create_task(_log_gateway_call(
                    db, cls.query_type, policy, _skipped,
                    _attempts, m.name, att_idx > 0, 0.0, total_ms,
                ))

            if trace is not None:
                trace["was_fallback"] = idx > 0
            return (
                safe_stream(),
                classification,
                model.name,
                model.provider,
            )

        except Exception as exc:
            attempt_ms = round((time.perf_counter() - attempt_t0) * 1000)
            attempt_record = {
                "model": model.name,
                "provider": model.provider,
                "outcome": type(exc).__name__,
                "latency_ms": attempt_ms,
            }
            if isinstance(exc, BadRequestError):
                attempt_record["error_message"] = str(exc)[:300]
            attempts.append(attempt_record)

            if isinstance(exc, AuthError):
                provider_registry.disable(model.provider, "auth_error")
            if isinstance(exc, ModelNotFoundError):
                registry.disable_model(model.name, f"404: {exc}")
            if router:
                router.breaker.record_failure(model.provider, exc)

            if router and router.quota:
                await router.quota.release_tokens(
                    provider=model.provider, model_key=model.name,
                    request_id=request_id, reserved_tokens=est_tokens,
                )

            last_error = exc
            logger.warning("Stream from %s failed: %s", model.name, exc)

    total_ms = round((time.perf_counter() - t0) * 1000)
    asyncio.create_task(_log_gateway_call(
        db, classification.query_type, policy, skipped,
        attempts, None, False, 0.0, total_ms,
    ))
    raise GatewayError(f"All models failed: {last_error}", attempts=attempts)
