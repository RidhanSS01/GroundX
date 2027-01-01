#!/usr/bin/env python3
"""Command-line client for /ws/voice: speak a question, hear (save) the answer, see the latency.

    python scripts/voice_client.py --say "how does bellman ford handle negative edges"
    python scripts/voice_client.py --wav question.wav --save answer.wav
    python scripts/voice_client.py --say "explain heaps" --interrupt-after-ms 1500

It behaves like the browser will: the "microphone" sends a 20 ms frame every 20 ms (silence when there
is nothing to say), so the server's end-of-speech detection and the latency numbers are realistic.
Input comes from a WAV file or, with --say, from the project's own TTS (repeatable, no recording).

Signing in: an admin account from GROUNDX_ADMIN_EMAIL / GROUNDX_ADMIN_PASSWORD (env or .env, no limits),
or --guest (a guest cookie: a few questions a day). Credentials and cookies are never printed.

TTFA is reported twice: as the SERVER measured it, and as THIS CLIENT saw it (last speech frame sent ->
first audio frame received), which also includes the network.

--say needs the Kokoro model files (data/models/kokoro/) and scipy; --wav needs only the standard library
and numpy. The WebSocket library is `websockets`.
"""
import argparse
import asyncio
import json
import os
import sys
import time
import wave
from dataclasses import dataclass, field

import httpx
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.dirname(__file__))

FRAME = 640            # 20 ms of 16 kHz mono s16le
FRAME_S = 0.02
SAMPLE_RATE = 16000


# ----------------------------------------------------------------------------- audio input
def read_wav_16k(path: str) -> bytes:
    """A WAV file as 16 kHz mono PCM s16le (resampled / mixed down if needed)."""
    from app.voice.audio import resample, wav_to_pcm
    pcm, rate = wav_to_pcm(open(path, "rb").read())
    return resample(pcm, rate, SAMPLE_RATE)


async def say_to_pcm(text: str, lead_ms: int = 300) -> bytes:
    """Speech for `text` made by the project's TTS (Kokoro), at 16 kHz, with a short lead-in of silence."""
    from pathlib import Path
    from app.voice.audio import resample
    from app.voice.config import load_voice_config
    from app.voice.tts import KokoroTTS

    cfg = load_voice_config(os.path.join(ROOT, "config", "voice.yaml"))
    tts = KokoroTTS(cfg.tts.engines["kokoro"], Path(ROOT))
    pcm = await tts.synthesize(text)
    await tts.aclose()
    return b"\x00\x00" * (SAMPLE_RATE * lead_ms // 1000) + resample(pcm, tts.sample_rate, SAMPLE_RATE)


def write_wav(path: str, pcm: bytes, rate: int) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


# ----------------------------------------------------------------------------- sign-in
async def login(base_url: str, guest: bool) -> tuple[str, str]:
    """(Cookie header, who) for the WebSocket handshake. Never prints a cookie value."""
    if not guest:
        try:
            from gx_client import MissingAdminCredentials, async_admin_client
            client = await async_admin_client(base_url)
            who = "admin"
        except Exception as exc:                     # missing credentials, server down, wrong password
            if exc.__class__.__name__ != "MissingAdminCredentials":
                raise
            print("No admin credentials (GROUNDX_ADMIN_EMAIL / GROUNDX_ADMIN_PASSWORD): using a guest cookie.", file=sys.stderr)
            guest = True
    if guest:
        client = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=20)
        (await client.get("/api/me/usage")).raise_for_status()          # the server issues the gx_guest cookie
        who = "guest"
    cookie = "; ".join(f"{c.name}={c.value}" for c in client.cookies.jar if c.name in ("gx_access", "gx_guest"))
    await client.aclose()
    return cookie, who


# ----------------------------------------------------------------------------- one run
@dataclass
class RunResult:
    events: list[tuple[float, dict]] = field(default_factory=list)       # (seconds since the run began, event)
    audio: dict[int, bytes] = field(default_factory=dict)                # sentence index -> PCM
    audio_rate: int = 24000
    audio_frames: list[tuple[float, int, int]] = field(default_factory=list)   # (time, sentence index, bytes)
    t0: float = 0.0
    t_speech_end: float | None = None
    t_first_audio: float | None = None
    t_barge_start: float | None = None
    t_interrupted: float | None = None
    stale_frames_after_interrupt: int = 0                              # old-answer audio that still arrived after "interrupted"
    close: tuple[int, str] | None = None

    def of(self, kind: str) -> list[dict]:
        return [e for _, e in self.events if e.get("type") == kind]

    @property
    def transcript(self) -> str:
        t = self.of("transcript")
        return t[0]["text"] if t else ""

    @property
    def answer(self) -> str:
        return "".join(e["text"] for e in self.of("answer_delta"))

    @property
    def metrics(self) -> dict | None:
        m = self.of("metrics")
        return m[0] if m else None

    @property
    def ttfa_client_ms(self) -> int | None:
        if self.t_speech_end is None or self.t_first_audio is None:
            return None
        return round((self.t_first_audio - self.t_speech_end) * 1000)

    def spoken_wav(self) -> bytes:
        return b"".join(self.audio[i] for i in sorted(self.audio))


async def run_utterance(
    url: str, cookie: str, pcm: bytes, *, conversation_id: str | None = None, domains: list[str] | None = None,
    origin: str | None = None, tail_ms: int = 1000, realtime: bool = True, interrupt_after_ms: int | None = None,
    interrupt_pcm: bytes | None = None, timeout_s: float = 90, on_event=None, stop_after_transcript: bool = False,
) -> RunResult:
    import websockets

    result = RunResult()
    headers = {"Cookie": cookie} if cookie else {}
    mic: asyncio.Queue[bytes] = asyncio.Queue()
    mic.put_nowait(pcm)
    done = asyncio.Event()
    state = {"first_audio": None, "barge_sent": False}

    async with websockets.connect(url, origin=origin, additional_headers=headers, max_size=None, open_timeout=15) as ws:
        result.t0 = time.perf_counter()
        start = {"type": "start", "sample_rate": SAMPLE_RATE, "format": "pcm_s16le"}
        if conversation_id:
            start["conversation_id"] = conversation_id
        if domains:
            start["domains"] = domains
        await ws.send(json.dumps(start))

        async def microphone():
            """A frame every 20 ms: the queued speech, then silence, like an open microphone."""
            buf = b""
            sent_frames = 0
            speech_frames_end: int | None = None
            tick = time.perf_counter()
            tail_frames = tail_ms // 20
            idle = 0
            while not done.is_set():
                if len(buf) < FRAME:
                    try:
                        buf += mic.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                if buf:
                    frame, buf = buf[:FRAME], buf[FRAME:]
                    frame = frame.ljust(FRAME, b"\x00")
                    idle = 0
                else:
                    frame = b"\x00" * FRAME
                    idle += 1
                await ws.send(frame)
                sent_frames += 1
                if result.t_speech_end is None and not buf and mic.empty() and idle == 0:
                    result.t_speech_end = time.perf_counter()               # the last frame of the question has just gone out
                if realtime:
                    tick += FRAME_S
                    await asyncio.sleep(max(0.0, tick - time.perf_counter()))
                else:
                    await asyncio.sleep(0)
            return sent_frames

        async def barger():
            if interrupt_after_ms is None or interrupt_pcm is None:
                return
            while state["first_audio"] is None and not done.is_set():
                await asyncio.sleep(0.005)
            await asyncio.sleep(interrupt_after_ms / 1000)
            if done.is_set():
                return
            state["barge_sent"] = True
            result.t_barge_start = time.perf_counter() - result.t0
            mic.put_nowait(interrupt_pcm)

        mic_task, barge_task = asyncio.create_task(microphone()), asyncio.create_task(barger())
        current_index = -1
        awaiting_next_answer = False                    # between "interrupted" and the next answer's audio_start
        try:
            while True:
                message = await asyncio.wait_for(ws.recv(), timeout_s)
                now = time.perf_counter() - result.t0
                if isinstance(message, bytes):
                    if awaiting_next_answer:
                        result.stale_frames_after_interrupt += 1
                    result.audio[current_index] = result.audio.get(current_index, b"") + message
                    result.audio_frames.append((now, current_index, len(message)))
                    if result.t_first_audio is None:
                        result.t_first_audio = time.perf_counter()
                        state["first_audio"] = now
                    continue
                event = json.loads(message)
                result.events.append((now, event))
                if on_event:
                    on_event(now, event)
                kind = event.get("type")
                if kind == "transcript" and stop_after_transcript:
                    break                                                   # only the recogniser is being measured
                if kind == "audio_start":
                    current_index = event["index"]
                    result.audio_rate = event["sample_rate"]
                    awaiting_next_answer = False
                elif kind == "interrupted":
                    result.t_interrupted = now
                    awaiting_next_answer = True
                elif kind == "done":
                    # An interrupted answer never completes, so the barge-in run ends with the next answer's done.
                    needed = 1 if result.t_interrupted is not None or not state["barge_sent"] else 2
                    if len(result.of("done")) >= needed:
                        break
                elif kind == "error" and event.get("code") in ("voice_limit", "voice_unavailable", "too_many_sessions", "guest_cookie_required",
                                                      "answer_unavailable", "stt_unavailable", "rate_limited", "unavailable"):
                    break
        except websockets.ConnectionClosed as exc:
            result.close = (exc.rcvd.code if exc.rcvd else 1006, exc.rcvd.reason if exc.rcvd else "")
        except asyncio.TimeoutError:
            result.events.append((time.perf_counter() - result.t0, {"type": "error", "code": "client_timeout", "message": f"nothing received for {timeout_s}s"}))
        finally:
            done.set()
            for task in (mic_task, barge_task):
                task.cancel()
            await asyncio.gather(mic_task, barge_task, return_exceptions=True)
            try:
                await ws.send(json.dumps({"type": "stop"}))
            except Exception:
                pass
    return result


# ----------------------------------------------------------------------------- reporting
def print_event(now: float, event: dict) -> None:
    kind = event["type"]
    if kind in ("answer_delta", "vad"):
        return
    detail = {k: v for k, v in event.items() if k not in ("type", "sources", "retrieval", "gateway", "text")}
    if kind in ("transcript", "sentence"):
        detail["text"] = event["text"]
    if kind == "sources":
        detail = {"count": len(event.get("sources", [])), "layer": (event.get("retrieval") or {}).get("layer")}
    print(f"  {now:7.2f}s  {kind:<12} {json.dumps(detail, ensure_ascii=False)[:160]}")


def print_latency(result: RunResult) -> None:
    m = result.metrics
    print("\nLatency")
    if result.ttfa_client_ms is not None:
        print(f"  TTFA seen by this client (last speech frame sent -> first audio frame received): {result.ttfa_client_ms} ms")
    if not m:
        print("  (no metrics event: the answer was interrupted or failed)")
        return
    print(f"  TTFA measured by the server (end of speech -> first audio frame sent):            {m['ttfa_ms']} ms")
    rows = [("endpoint (silence needed to know speech ended)", m["endpoint_ms"]), ("speech recognition", m["stt_ms"]),
            ("admission", m["admission_ms"]), ("rewrite", m["rewrite_ms"]), ("cache lookup", m["cache_ms"]),
            ("retrieval", m["retrieval_ms"]), ("model first token", m["llm_first_token_ms"]),
            ("first sentence ready (after first token)", m["first_sentence_ready_ms"]),
            ("speech synthesis of the first sentence", m["tts_first_chunk_ms"]), ("not accounted for", m["unaccounted_ms"])]
    for name, value in rows:
        print(f"    {name:<48} {'-' if value is None else value:>6} ms")
    print(f"  stt={m['stt_model']}  layer={m['layer']}  tts_cache_hit={m['tts_cache_hit']}  total={m['total_ms']} ms")


async def main() -> int:
    ap = argparse.ArgumentParser(description="Talk to /ws/voice from the command line")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--wav", help="a WAV file with the question")
    src.add_argument("--say", help="text to speak (made with the project's TTS)")
    ap.add_argument("--conversation", help="continue this conversation id")
    ap.add_argument("--domains", help="comma-separated domain filter")
    ap.add_argument("--save", help="write the spoken answer to this WAV file")
    ap.add_argument("--interrupt-after-ms", type=int, help="speak again this long after the first answer audio arrives (barge-in test)")
    ap.add_argument("--interrupt-say", default="wait, tell me about heaps instead", help="what the interruption says")
    ap.add_argument("--base-url", default=os.environ.get("GX_BASE_URL", "http://localhost:8000"))
    ap.add_argument("--guest", action="store_true", help="use a guest cookie instead of the admin account")
    ap.add_argument("--origin", help="Origin header to send (omit to behave like a non-browser client)")
    ap.add_argument("--no-realtime", action="store_true", help="send audio as fast as possible (latency numbers are then not meaningful)")
    args = ap.parse_args()
    if not (args.wav or args.say):
        ap.error("give --wav FILE or --say TEXT")

    pcm = read_wav_16k(args.wav) if args.wav else await say_to_pcm(args.say)
    interrupt_pcm = await say_to_pcm(args.interrupt_say, lead_ms=0) if args.interrupt_after_ms is not None else None
    cookie, who = await login(args.base_url, args.guest)
    url = args.base_url.replace("http", "ws", 1).rstrip("/") + "/ws/voice"
    print(f"Connected as {who} to {url}; question {len(pcm) / 32000:.1f} s of speech\n")
    result = await run_utterance(
        url, cookie, pcm, conversation_id=args.conversation, domains=args.domains.split(",") if args.domains else None,
        origin=args.origin, realtime=not args.no_realtime, interrupt_after_ms=args.interrupt_after_ms,
        interrupt_pcm=interrupt_pcm, on_event=print_event,
    )
    print(f"\nTranscript: {result.transcript!r}")
    print(f"Answer on screen: {result.answer.strip()[:600]}")
    spoken = " ".join(e["text"] for e in result.of("sentence"))
    print(f"Spoken: {spoken[:600]}")
    if result.audio and args.save:
        write_wav(args.save, result.spoken_wav(), result.audio_rate)
        print(f"Saved {len(result.spoken_wav()) / 2 / result.audio_rate:.1f} s of spoken answer to {args.save}")
    if result.t_interrupted is not None:
        print(f"\nBarge-in: speech began at {result.t_barge_start:.2f}s, 'interrupted' arrived at {result.t_interrupted:.2f}s, "
              f"old-answer audio frames that arrived after it: {result.stale_frames_after_interrupt} (a frame is 100 ms)")
    errors = result.of("error")
    if errors:
        print("Errors:", [(e["code"], e.get("message")) for e in errors])
    if result.close:
        print("Closed by server:", result.close)
    print_latency(result)
    return 0 if result.transcript and not errors else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
