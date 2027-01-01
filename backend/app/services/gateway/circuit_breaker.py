"""Circuit breaker per provider (CLOSED → OPEN → HALF_OPEN).

What counts as a failure: ProviderServerError, ProviderTimeoutError,
ProviderConnectionError — these indicate the provider itself is unhealthy.

What does NOT count: RateLimitedError (quota, not health — handled by the
quota tracker), BadRequestError and ContextLengthError (request problems,
not provider problems). This distinction is a common interview follow-up.

State is in-memory (single process). With multiple workers, each would have
its own view — move to Redis if running more than one worker.
"""
from app.adapters.errors import (
    ProviderConnectionError,
    ProviderServerError,
    ProviderTimeoutError,
)

HEALTH_FAILURES = (ProviderServerError, ProviderTimeoutError, ProviderConnectionError)


class CircuitBreaker:
    def __init__(
        self,
        failure_threshold: int = 3,
        cooldown_s: float = 30.0,
        max_cooldown_s: float = 300.0,
        clock=None,
    ):
        self.failure_threshold = failure_threshold
        self.base_cooldown_s = cooldown_s
        self.max_cooldown_s = max_cooldown_s
        self._clock = clock or self._default_clock
        self._states: dict[str, _BreakerState] = {}

    @staticmethod
    def _default_clock() -> float:
        import time
        return time.time()

    def _get(self, provider: str) -> "_BreakerState":
        if provider not in self._states:
            self._states[provider] = _BreakerState(
                self.failure_threshold, self.base_cooldown_s, self.max_cooldown_s,
            )
        return self._states[provider]

    def may_attempt(self, provider: str) -> bool:
        """Read-only check: could this provider accept an attempt right now?
        Does NOT consume the half-open trial. Use for pre-filtering candidates."""
        state = self._get(provider)
        now = self._clock()
        if state.status == "closed":
            return True
        if state.status == "open":
            return now >= state.open_until
        return not state.half_open_used

    def acquire_attempt(self, provider: str) -> bool:
        """Grant one attempt. In HALF_OPEN this consumes the single trial.
        Returns False if the circuit is open or the trial was already used."""
        state = self._get(provider)
        now = self._clock()

        if state.status == "closed":
            return True

        if state.status == "open":
            if now >= state.open_until:
                state.status = "half_open"
                state.half_open_used = False
            else:
                return False

        # half_open — allow exactly one trial
        if not state.half_open_used:
            state.half_open_used = True
            return True
        return False

    def is_closed(self, provider: str) -> bool:
        return self.acquire_attempt(provider)

    def record_success(self, provider: str) -> None:
        state = self._get(provider)
        state.consecutive_failures = 0
        state.status = "closed"
        state.current_cooldown = self.base_cooldown_s
        state.half_open_used = False

    def record_failure(self, provider: str, error: Exception) -> None:
        if not isinstance(error, HEALTH_FAILURES):
            return

        state = self._get(provider)
        state.consecutive_failures += 1

        now = self._clock()
        effective_status = state.status
        if effective_status == "open" and now >= state.open_until:
            effective_status = "half_open"
            state.status = "half_open"

        if effective_status == "half_open":
            state.current_cooldown = min(
                state.current_cooldown * 2, self.max_cooldown_s,
            )
            state.status = "open"
            state.open_until = now + state.current_cooldown
            state.half_open_used = False
            state.last_error = str(error)
            return

        if state.consecutive_failures >= self.failure_threshold:
            state.status = "open"
            state.open_until = now + state.current_cooldown
            state.last_error = str(error)

    def get_state(self, provider: str) -> dict:
        state = self._get(provider)
        now = self._clock()
        status = state.status
        if status == "open" and now >= state.open_until:
            status = "half_open"
        return {
            "status": status,
            "consecutive_failures": state.consecutive_failures,
            "open_until": state.open_until if state.status == "open" else None,
            "last_error": state.last_error,
        }


class _BreakerState:
    def __init__(self, threshold: int, cooldown: float, max_cooldown: float):
        self.status = "closed"
        self.consecutive_failures = 0
        self.open_until: float = 0
        self.current_cooldown = cooldown
        self.half_open_used = False
        self.last_error: str | None = None
