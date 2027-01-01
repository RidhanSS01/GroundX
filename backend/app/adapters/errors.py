"""Typed error taxonomy for LLM adapters.

Every adapter maps HTTP/network failures to one of these so the gateway
can make retry/fallback/circuit-breaker decisions without inspecting
provider-specific details.
"""


class LLMAdapterError(Exception):
    pass


class RateLimitedError(LLMAdapterError):
    def __init__(
        self,
        message: str = "Rate limited",
        retry_after_s: float | None = None,
        scope: str | None = None,
    ):
        super().__init__(message)
        self.retry_after_s = retry_after_s
        self.scope = scope


class ProviderTimeoutError(LLMAdapterError):
    def __init__(self, phase: str = "total", message: str = "Timeout"):
        super().__init__(message)
        self.phase = phase


class ProviderServerError(LLMAdapterError):
    def __init__(self, status: int, message: str = "Server error"):
        super().__init__(message)
        self.status = status


class AuthError(LLMAdapterError):
    pass


class BadRequestError(LLMAdapterError):
    pass


class ContextLengthError(LLMAdapterError):
    pass


class ProviderConnectionError(LLMAdapterError):
    pass


class ModelNotFoundError(LLMAdapterError):
    def __init__(self, model_id: str, provider: str, message: str = ""):
        super().__init__(message or f"Model '{model_id}' not found at {provider}")
        self.model_id = model_id
        self.provider = provider
