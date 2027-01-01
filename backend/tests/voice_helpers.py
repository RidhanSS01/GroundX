"""Shared scaffolding for voice session tests: an in-memory transport, scripted speech, fake services."""
import asyncio
import copy
import json
from pathlib import Path

import numpy as np
import yaml

from app.voice.config import parse_voice_config
from app.voice.fakes import FakeSTT, FakeTTS, encode_speech
from app.voice.services import VoiceServices
from app.voice.session import Disconnected, Frame, VoiceSession
from app.voice.stt import STTChain
from app.voice.tts import TTSChain

ROOT = Path(__file__).resolve().parents[2]
RAW = yaml.safe_load((ROOT / "config" / "voice.yaml").read_text())
FRAME = 640                          # 20 ms of 16 kHz s16le


def voice_config(**overrides):
    raw = copy.deepcopy(RAW)
    raw["vad"]["engine"] = "fake"
    raw["stt"] = {"chain": ["fake"]}
    raw["tts"] = {"chain": ["fake"], "cache": raw["tts"]["cache"]}
    for path, value in overrides.items():
        section, key = path.split("__")
        raw[section][key] = value
    return parse_voice_config(raw)


def make_services(cfg=None, stt=None, tts=None, cache=None):
    cfg = cfg or voice_config()
    services = VoiceServices(cfg, STTChain([stt or FakeSTT()]), TTSChain([tts or FakeTTS(ms_per_word=20)], cache), mode="fake")
    services.ready.set()
    return services


def silence(ms: int) -> bytes:
    return b"\x00\x00" * (16 * ms)


def speech(text: str, tail_ms: int = 900) -> bytes:
    """What the browser would send for someone saying `text`, then pausing."""
    return encode_speech(text) + silence(tail_ms)


def tone_only(ms: int) -> bytes:
    from app.voice.fakes import tone
    return tone(ms, 16000)


class MemoryTransport:
    """The client's end of the socket, in memory. Records everything the server sends, in order."""

    def __init__(self, send_delay: float = 0.0):
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.log: list[tuple[str, object]] = []          # ("json", dict) | ("bytes", n_bytes) in send order
        self.closed: tuple[int, str] | None = None
        self.send_delay = send_delay
        self.gate: asyncio.Event | None = None            # make every send wait until set
        self.bytes_gate: asyncio.Event | None = None      # make only audio frames wait (a client that stops reading audio)
        self._closed_evt = asyncio.Event()

    # server side
    async def send_json(self, data):
        if self.gate is not None:
            await self.gate.wait()
        self.log.append(("json", copy.deepcopy(data)))
        if self.send_delay:
            await asyncio.sleep(self.send_delay)

    async def send_bytes(self, data):
        if self.gate is not None:
            await self.gate.wait()
        if self.bytes_gate is not None:
            await self.bytes_gate.wait()
        self.log.append(("bytes", len(data)))
        if self.send_delay:
            await asyncio.sleep(self.send_delay)

    async def receive(self):
        item = await self.inbox.get()
        if item is None:
            raise Disconnected()
        return item

    async def close(self, code, reason=""):
        self.closed = (code, reason)
        self._closed_evt.set()

    # client side
    def send_text(self, **msg):
        self.inbox.put_nowait(Frame("text", json.dumps(msg)))

    def send_audio(self, pcm: bytes, frame: int = FRAME):
        for i in range(0, len(pcm), frame):
            self.inbox.put_nowait(Frame("bytes", pcm[i:i + frame]))

    def hang_up(self):
        self.inbox.put_nowait(None)

    # inspection
    def events(self, kind: str | None = None) -> list[dict]:
        out = [d for t, d in self.log if t == "json"]
        return [e for e in out if kind is None or e.get("type") == kind]

    def sequence(self) -> list[str]:
        """The order of everything sent: event types, with 'audio' for each binary frame."""
        return ["audio" if t == "bytes" else d["type"] for t, d in self.log]

    def audio_bytes(self) -> int:
        return sum(d for t, d in self.log if t == "bytes")


async def settle(predicate, timeout: float = 5.0, interval: float = 0.005):
    """Wait until `predicate()` is true (the session runs as its own task)."""
    t = asyncio.get_running_loop().time()
    while not predicate():
        if asyncio.get_running_loop().time() - t > timeout:
            raise AssertionError("condition not reached in time")
        await asyncio.sleep(interval)


def start_session(request, identity, services, transport, **kw):
    session = VoiceSession(request=request, identity=identity, services=services, transport=transport, **kw)
    return session, asyncio.create_task(session.run())
