"""Speech-to-text adapters and the chain that picks between them.

Same pattern as the LLM gateway: an interface, typed errors (the gateway's own), a circuit breaker per
engine (the gateway's class), and fallback down a configured chain. English only (`language="en"`).
"""
import asyncio
import logging
import math
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx

from app.adapters.errors import (
    AuthError, BadRequestError, ProviderConnectionError, ProviderServerError, ProviderTimeoutError, RateLimitedError,
)
from app.services.gateway.circuit_breaker import CircuitBreaker
from app.voice.audio import pcm_ms, pcm_to_float, pcm_to_wav
from app.voice.stt_base import STTAdapter, Transcript

logger = logging.getLogger(__name__)

GROQ_TRANSCRIPTIONS = "/audio/transcriptions"


class AllSTTEnginesFailed(Exception):
    def __init__(self, attempts: list[dict]):
        super().__init__("no speech recognition engine was available: " + ", ".join(f"{a['engine']}={a['outcome']}" for a in attempts))
        self.attempts = attempts


class GroqWhisperSTT(STTAdapter):
    """Groq's hosted Whisper over the provider's shared HTTP client (no per-call connection setup)."""

    name = "groq-whisper"

    def __init__(self, groq_adapter, cfg: dict, prompt: str = "", quota=None):
        self.adapter = groq_adapter             # the Groq LLM adapter: its shared client, base URL and key
        self.model = cfg["model"]
        self.timeout_s = float(cfg["timeout_s"])
        self.limits = {k: cfg[k] for k in ("rpm", "rpd") if cfg.get(k)}
        if cfg.get("audio_seconds_per_day"):
            self.limits["tpd"] = cfg["audio_seconds_per_day"]       # audio seconds are counted as "tokens"
        self.prompt = prompt
        self.quota = quota

    async def transcribe(self, pcm: bytes, sample_rate: int) -> Transcript:
        audio_ms = pcm_ms(pcm, sample_rate)
        if self.quota is not None:
            allowed, reason = await self.quota.try_acquire(
                provider="groq", model_key=self.model, provider_limits={}, model_limits=self.limits,
                estimated_tokens=max(1, math.ceil(audio_ms / 1000)), request_id=uuid.uuid4().hex,
            )
            if not allowed:
                raise RateLimitedError(f"quota: {reason}", scope=reason)
        t0 = time.perf_counter()
        data = {"model": self.model, "language": "en", "response_format": "json", "temperature": "0"}
        if self.prompt:
            data["prompt"] = self.prompt
        headers = {k: v for k, v in self.adapter._headers().items() if k.lower() == "authorization"}
        try:
            resp = await self.adapter.client.post(
                f"{self.adapter.base_url}{GROQ_TRANSCRIPTIONS}", headers=headers, data=data,
                files={"file": ("utterance.wav", pcm_to_wav(pcm, sample_rate), "audio/wav")},
                timeout=httpx.Timeout(self.timeout_s, connect=5.0),
            )
            resp.raise_for_status()
            payload = resp.json()
        except httpx.HTTPStatusError as exc:
            error = self._map(exc)
            if isinstance(error, RateLimitedError) and self.quota is not None:
                # Groq itself says we are over: stop sending until it says we may (one model, not the provider).
                await self.quota.mark_blocked("groq", time.time() + (error.retry_after_s or 60), model_key=self.model)
            raise error from exc
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("total", "speech recognition timed out") from exc
        except (httpx.ConnectError, httpx.NetworkError, OSError) as exc:
            raise ProviderConnectionError(str(exc)) from exc
        return Transcript(
            text=(payload.get("text") or "").strip(), audio_ms=audio_ms, model=self.model,
            latency_ms=(time.perf_counter() - t0) * 1000,
        )

    def _map(self, exc: httpx.HTTPStatusError) -> Exception:
        status = exc.response.status_code
        if status == 429:
            retry = exc.response.headers.get("retry-after")
            return RateLimitedError("Groq transcription rate limited", retry_after_s=float(retry) if retry and retry.replace(".", "", 1).isdigit() else None)
        if status in (401, 403):
            return AuthError("Groq rejected the API key")
        if status in (400, 413, 422):
            return BadRequestError(f"Groq transcription rejected the request ({status})")
        return ProviderServerError(status, f"Groq transcription failed ({status})")


class LocalWhisperSTT(STTAdapter):
    """faster-whisper on this machine. The model is loaded once, in a worker thread; inference runs on
    its own single-thread executor so it never blocks the event loop and never runs two at once."""

    name = "local-whisper"

    def __init__(self, cfg: dict, executor: ThreadPoolExecutor | None = None):
        self.model_name = cfg["model"]
        self.compute_type = cfg["compute_type"]
        self.beam_size = int(cfg["beam_size"])
        self.prompt = ""
        self._executor = executor or ThreadPoolExecutor(max_workers=1, thread_name_prefix="stt")
        self._model = None
        self._load_lock = asyncio.Lock()

    def _load(self):
        from faster_whisper import WhisperModel
        return WhisperModel(self.model_name, device="cpu", compute_type=self.compute_type)

    async def load(self) -> None:
        async with self._load_lock:
            if self._model is None:
                loop = asyncio.get_running_loop()
                self._model = await loop.run_in_executor(self._executor, self._load)

    def _run(self, audio, prompt: str) -> str:
        segments, _info = self._model.transcribe(
            audio, language="en", beam_size=self.beam_size, vad_filter=False,       # we already segmented
            condition_on_previous_text=False, initial_prompt=prompt or None,
        )
        return " ".join(s.text.strip() for s in segments).strip()

    async def transcribe(self, pcm: bytes, sample_rate: int) -> Transcript:
        if self._model is None:
            await self.load()
        t0 = time.perf_counter()
        loop = asyncio.get_running_loop()
        try:
            text = await loop.run_in_executor(self._executor, self._run, pcm_to_float(pcm), self.prompt)
        except Exception as exc:
            raise ProviderServerError(500, f"local speech recognition failed: {type(exc).__name__}") from exc
        return Transcript(text=text, audio_ms=pcm_ms(pcm, sample_rate), model=f"faster-whisper:{self.model_name}",
                          latency_ms=(time.perf_counter() - t0) * 1000)

    async def aclose(self) -> None:
        self._executor.shutdown(wait=False)


class STTChain:
    """Try each engine in order; skip one whose circuit is open; fall through on failure."""

    def __init__(self, engines: list[STTAdapter], breaker: CircuitBreaker | None = None):
        self.engines = engines
        self.breaker = breaker or CircuitBreaker(failure_threshold=3, cooldown_s=30, max_cooldown_s=300)
        self.last_attempts: list[dict] = []

    async def transcribe(self, pcm: bytes, sample_rate: int) -> Transcript:
        attempts: list[dict] = []
        self.last_attempts = attempts
        for engine in self.engines:
            if not self.breaker.acquire_attempt(engine.name):
                attempts.append({"engine": engine.name, "outcome": "circuit_open"})
                continue
            try:
                result = await engine.transcribe(pcm, sample_rate)
            except Exception as exc:
                self.breaker.record_failure(engine.name, exc)
                attempts.append({"engine": engine.name, "outcome": type(exc).__name__})
                logger.warning("Speech recognition by %s failed (%s)", engine.name, type(exc).__name__)
                continue
            self.breaker.record_success(engine.name)
            attempts.append({"engine": engine.name, "outcome": "success"})
            return result
        raise AllSTTEnginesFailed(attempts)

    def state(self) -> dict:
        return {e.name: self.breaker.get_state(e.name) for e in self.engines}

    async def aclose(self) -> None:
        for engine in self.engines:
            await engine.aclose()
