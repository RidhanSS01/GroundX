"""Text-to-speech: Kokoro (local), a chain with fallback, and an on-disk cache of synthesised sentences."""
import asyncio
import hashlib
import logging
import os
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.adapters.errors import ProviderServerError
from app.services.gateway.circuit_breaker import CircuitBreaker
from app.voice.audio import float_to_pcm
from app.voice.tts_base import TTSAdapter

logger = logging.getLogger(__name__)


class AllTTSEnginesFailed(Exception):
    def __init__(self, attempts: list[dict]):
        super().__init__("no speech synthesis engine was available: " + ", ".join(f"{a['engine']}={a['outcome']}" for a in attempts))
        self.attempts = attempts


class KokoroTTS(TTSAdapter):
    """Kokoro-82M through kokoro-onnx. Synthesis runs on its own single-thread executor."""

    name = "kokoro"

    def __init__(self, cfg: dict, project_root: Path, executor: ThreadPoolExecutor | None = None):
        self.model_path = _resolve(cfg["model_path"], project_root)
        self.voices_path = _resolve(cfg["voices_path"], project_root)
        self.voice = cfg["voice"]
        self.lang = cfg["lang"]
        self.speed = float(cfg["speed"])
        self.sample_rate = int(cfg["sample_rate"])
        self._executor = executor or ThreadPoolExecutor(max_workers=1, thread_name_prefix="tts")
        self._engine = None
        self._load_lock = asyncio.Lock()

    def _load(self):
        if not os.path.exists(self.model_path) or not os.path.exists(self.voices_path):
            raise FileNotFoundError(f"Kokoro model files not found ({self.model_path}, {self.voices_path})")
        from kokoro_onnx import Kokoro
        return Kokoro(self.model_path, self.voices_path)

    async def load(self) -> None:
        async with self._load_lock:
            if self._engine is None:
                loop = asyncio.get_running_loop()
                self._engine = await loop.run_in_executor(self._executor, self._load)

    def _run(self, text: str) -> bytes:
        samples, rate = self._engine.create(text, voice=self.voice, speed=self.speed, lang=self.lang)
        if rate != self.sample_rate:
            raise RuntimeError(f"Kokoro produced {rate} Hz, expected {self.sample_rate}")
        return float_to_pcm(samples)

    async def synthesize(self, text: str) -> bytes:
        if self._engine is None:
            try:
                await self.load()
            except Exception as exc:
                raise ProviderServerError(500, f"speech synthesis could not start: {type(exc).__name__}") from exc
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(self._executor, self._run, text)
        except Exception as exc:
            raise ProviderServerError(500, f"speech synthesis failed: {type(exc).__name__}") from exc

    async def aclose(self) -> None:
        self._executor.shutdown(wait=False)


def _resolve(path: str, root: Path) -> str:
    return path if os.path.isabs(path) else str(root / path)


class TTSCache:
    """Synthesised sentences on disk. Key = SHA-256 of (spoken text + engine + voice + speed + rate);
    value = raw PCM. Least-recently-used files are evicted once the folder passes `max_mb`.

    The index (key -> size, in recency order) is rebuilt from the folder at start-up and kept in memory;
    file reads and writes happen in worker threads so the event loop never waits on the disk."""

    def __init__(self, directory: str | Path, max_mb: int, clock=time.time, max_bytes: int | None = None):
        self.dir = Path(directory)
        self.max_bytes = max_bytes if max_bytes is not None else int(max_mb) * 1024 * 1024
        self.clock = clock
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self._lock = threading.Lock()
        self._index: OrderedDict[str, int] = OrderedDict()
        self.dir.mkdir(parents=True, exist_ok=True)
        files = sorted((p for p in self.dir.glob("*.pcm")), key=lambda p: p.stat().st_mtime)
        for p in files:
            self._index[p.stem] = p.stat().st_size

    @staticmethod
    def key(text: str, identity: str) -> str:
        return hashlib.sha256(f"{text}\x00{identity}".encode()).hexdigest()

    @property
    def total_bytes(self) -> int:
        return sum(self._index.values())

    def _get(self, key: str) -> bytes | None:
        with self._lock:
            if key not in self._index:
                self.misses += 1
                return None
            try:
                data = (self.dir / f"{key}.pcm").read_bytes()
            except OSError:
                self._index.pop(key, None)
                self.misses += 1
                return None
            self._index.move_to_end(key)
            self.hits += 1
        try:
            os.utime(self.dir / f"{key}.pcm", (self.clock(), self.clock()))     # recency survives a restart
        except OSError:
            pass
        return data

    def _put(self, key: str, pcm: bytes) -> None:
        if not pcm or len(pcm) > self.max_bytes:
            return
        tmp = self.dir / f"{key}.tmp{os.getpid()}-{threading.get_ident()}"
        tmp.write_bytes(pcm)
        with self._lock:
            os.replace(tmp, self.dir / f"{key}.pcm")
            self._index[key] = len(pcm)
            self._index.move_to_end(key)
            while sum(self._index.values()) > self.max_bytes and len(self._index) > 1:
                old, _size = next(iter(self._index.items()))
                if old == key:
                    break
                self._index.pop(old)
                (self.dir / f"{old}.pcm").unlink(missing_ok=True)
                self.evictions += 1

    async def get(self, text: str, identity: str) -> bytes | None:
        return await asyncio.to_thread(self._get, self.key(text, identity))

    async def put(self, text: str, identity: str, pcm: bytes) -> None:
        await asyncio.to_thread(self._put, self.key(text, identity), pcm)

    def stats(self) -> dict:
        return {"entries": len(self._index), "bytes": self.total_bytes, "max_bytes": self.max_bytes,
                "hits": self.hits, "misses": self.misses, "evictions": self.evictions}


class TTSChain:
    """Cache first, then each engine in order (skipping one whose circuit is open)."""

    def __init__(self, engines: list[TTSAdapter], cache: TTSCache | None = None, breaker: CircuitBreaker | None = None):
        self.engines = engines
        self.cache = cache
        self.breaker = breaker or CircuitBreaker(failure_threshold=3, cooldown_s=30, max_cooldown_s=300)

    @property
    def sample_rate(self) -> int:
        return self.engines[0].sample_rate

    async def synthesize(self, text: str) -> tuple[bytes, int, bool]:
        """(PCM, sample rate, was it a cache hit)."""
        attempts: list[dict] = []
        for engine in self.engines:
            identity = engine.cache_identity()
            if self.cache is not None:
                cached = await self.cache.get(text, identity)
                if cached is not None:
                    return cached, engine.sample_rate, True
            if not self.breaker.acquire_attempt(engine.name):
                attempts.append({"engine": engine.name, "outcome": "circuit_open"})
                continue
            try:
                pcm = await engine.synthesize(text)
            except Exception as exc:
                self.breaker.record_failure(engine.name, exc)
                attempts.append({"engine": engine.name, "outcome": type(exc).__name__})
                logger.warning("Speech synthesis by %s failed (%s)", engine.name, type(exc).__name__)
                continue
            self.breaker.record_success(engine.name)
            if self.cache is not None:
                try:
                    await self.cache.put(text, identity, pcm)
                except OSError:
                    logger.warning("Could not write the TTS cache", exc_info=True)
            return pcm, engine.sample_rate, False
        raise AllTTSEnginesFailed(attempts)

    def state(self) -> dict:
        return {e.name: self.breaker.get_state(e.name) for e in self.engines}

    async def aclose(self) -> None:
        for engine in self.engines:
            await engine.aclose()
