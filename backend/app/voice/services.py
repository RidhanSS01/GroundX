"""Everything a voice session needs that outlives one session: configuration, the STT and TTS chains,
the TTS cache and the worker threads. Built once at start-up.

CPU-bound work (VAD, speech recognition, synthesis) runs on dedicated small executors, never on the
event loop. Models are loaded in the background so the server starts at once; the first voice session
waits for them (with a timeout) if they are not ready yet.
"""
import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.voice.config import VoiceConfig
from app.voice.fakes import FakeSTT, FakeTTS
from app.voice.stt import GroqWhisperSTT, LocalWhisperSTT, STTChain
from app.voice.tts import KokoroTTS, TTSCache, TTSChain
from app.voice.vad import VADEngine, make_vad

logger = logging.getLogger(__name__)


class VoiceServices:
    def __init__(self, config: VoiceConfig, stt: STTChain, tts: TTSChain, mode: str = "real", vad_workers: int = 2):
        self.config = config
        self.stt = stt
        self.tts = tts
        self.mode = mode
        self.vad_pool = ThreadPoolExecutor(max_workers=vad_workers, thread_name_prefix="vad")
        self.ready = asyncio.Event()
        self.load_error: str | None = None
        self._load_task: asyncio.Task | None = None
        self.load_ms: dict[str, int] = {}

    def new_vad(self) -> VADEngine:
        return make_vad("fake" if self.mode == "fake" else self.config.vad.engine)

    # -- loading -------------------------------------------------------------------------
    def start_loading(self) -> None:
        if self._load_task is None:
            self._load_task = asyncio.create_task(self._load())

    async def _load(self) -> None:
        try:
            for engine in self.stt.engines:
                if isinstance(engine, LocalWhisperSTT):
                    t = time.perf_counter()
                    await engine.load()
                    await engine.transcribe(b"\x00\x00" * 16000, 16000)          # warm-up: the first call is slow
                    self.load_ms["local-whisper"] = round((time.perf_counter() - t) * 1000)
            for engine in self.tts.engines:
                if isinstance(engine, KokoroTTS):
                    t = time.perf_counter()
                    await engine.load()
                    await engine.synthesize("Ready.")
                    self.load_ms["kokoro"] = round((time.perf_counter() - t) * 1000)
            self.new_vad()                                                         # loads the VAD model once (cached by the library)
        except Exception as exc:
            self.load_error = f"{type(exc).__name__}: {exc}"
            logger.error("Voice models failed to load: %s", self.load_error)
        finally:
            self.ready.set()

    async def wait_ready(self, timeout: float = 60.0) -> bool:
        """True when the models loaded (or none were needed); False on timeout or a load failure."""
        self.start_loading()
        try:
            await asyncio.wait_for(self.ready.wait(), timeout)
        except asyncio.TimeoutError:
            return False
        return self.load_error is None

    # -- status and shutdown ---------------------------------------------------------------
    def status(self) -> dict:
        return {
            "mode": self.mode, "ready": self.ready.is_set() and self.load_error is None, "load_error": self.load_error,
            "load_ms": self.load_ms, "stt": self.stt.state(), "tts": self.tts.state(),
            "tts_cache": self.tts.cache.stats() if self.tts.cache else None,
        }

    async def aclose(self) -> None:
        if self._load_task and not self._load_task.done():
            self._load_task.cancel()
        await self.stt.aclose()
        await self.tts.aclose()
        self.vad_pool.shutdown(wait=False)


def build_voice_services(config: VoiceConfig, settings, project_root: Path, provider_registry=None, quota=None) -> VoiceServices:
    """Real engines from config, or fakes when VOICE_MODE=fake."""
    mode = settings.VOICE_MODE
    cache = TTSCache(_dir(config.tts.cache_dir, project_root), config.tts.cache_max_mb) if mode == "real" else None
    if mode == "fake":
        return VoiceServices(config, STTChain([FakeSTT()]), TTSChain([FakeTTS()], cache), mode="fake")

    stt_engines = []
    for name in config.stt.chain:
        cfg = config.stt.engines[name]
        if name == "groq-whisper":
            groq = provider_registry.adapters.get("groq") if provider_registry else None
            if groq is None or not provider_registry.is_enabled("groq"):
                logger.warning("groq-whisper is in the STT chain but Groq is not enabled (no key): skipping it")
                continue
            stt_engines.append(GroqWhisperSTT(groq, cfg, prompt=config.stt.prompt, quota=quota))
        elif name == "local-whisper":
            local = LocalWhisperSTT(cfg)
            local.prompt = config.stt.prompt
            stt_engines.append(local)
    tts_engines = [KokoroTTS(config.tts.engines[n], project_root) for n in config.tts.chain if n == "kokoro"]
    if not stt_engines or not tts_engines:
        raise RuntimeError("voice: no usable speech recognition or synthesis engine is configured")
    return VoiceServices(config, STTChain(stt_engines), TTSChain(tts_engines, cache), mode="real")


def _dir(path: str, root: Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else root / p
