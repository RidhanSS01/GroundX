"""Fake speech engines: no models, no network, fully deterministic (VOICE_MODE=fake, unit tests, the e2e stack).

`FakeTTS` turns text into a tone whose bytes also *carry the text*, and `FakeSTT` reads it back, so a
"spoken" question survives the trip through the real pipeline (VAD, segmenter, chain, WebSocket)
without any model. Audio that carries no text transcribes to a fixed placeholder.
"""
import asyncio
import math

import numpy as np

from app.voice.audio import float_to_pcm, pcm_ms
from app.voice.stt_base import STTAdapter, Transcript
from app.voice.tts_base import TTSAdapter

MAGIC = b"GXFAKE\x00\x01"
TONE_HZ = 220.0


def tone(ms: float, sample_rate: int, amp: float = 0.3, hz: float = TONE_HZ) -> bytes:
    n = int(sample_rate * ms / 1000)
    t = np.arange(n) / sample_rate
    return float_to_pcm((np.sin(2 * np.pi * hz * t) * amp).astype(np.float32))


def encode_speech(text: str, sample_rate: int = 16000) -> bytes:
    """Audio of `text`: 160 ms of tone, the text hidden in a few samples, then tone for about 70 ms per word."""
    payload = text.encode("utf-8")[:2000]
    words = max(1, len(text.split()))
    return tone(160, sample_rate) + MAGIC + len(payload).to_bytes(2, "little") + payload + (b"\x00" if len(payload) % 2 else b"") + tone(70 * words, sample_rate)


def decode_speech(pcm: bytes) -> str | None:
    i = pcm.find(MAGIC)
    if i < 0:
        return None
    start = i + len(MAGIC)
    n = int.from_bytes(pcm[start:start + 2], "little")
    return pcm[start + 2:start + 2 + n].decode("utf-8", errors="replace")


class FakeSTT(STTAdapter):
    name = "fake"

    def __init__(self, script: list[str] | None = None, delay_ms: int = 0):
        self.script = list(script or [])
        self.delay_s = delay_ms / 1000
        self.calls: list[int] = []

    async def transcribe(self, pcm: bytes, sample_rate: int) -> Transcript:
        self.calls.append(len(pcm))
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        text = self.script.pop(0) if self.script else (decode_speech(pcm) or "")
        return Transcript(text=text, audio_ms=pcm_ms(pcm, sample_rate), model="fake", latency_ms=self.delay_s * 1000)


class FakeTTS(TTSAdapter):
    name = "fake"
    voice = "fake"
    speed = 1.0

    def __init__(self, sample_rate: int = 24000, delay_ms: int = 0, fail_on: str | None = None, ms_per_word: int = 120):
        self.sample_rate = sample_rate
        self.ms_per_word = ms_per_word
        self.delay_s = delay_ms / 1000
        self.fail_on = fail_on
        self.spoken: list[str] = []

    async def synthesize(self, text: str) -> bytes:
        if self.fail_on and self.fail_on in text:
            from app.adapters.errors import ProviderServerError
            raise ProviderServerError(500, "fake TTS failure")
        self.spoken.append(text)
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        words = max(1, len(text.split()))
        return tone(math.ceil(self.ms_per_word * words), self.sample_rate, hz=180.0 + (hash(text) % 7) * 20)
