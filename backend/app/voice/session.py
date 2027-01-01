"""One voice session: audio in, a spoken and written answer out, interruptible at any time.

    listening -> transcribing -> thinking -> speaking -> listening        (and `interrupted`, transiently)

Audio frames go through the VAD/segmenter (off the event loop). A finished utterance is transcribed,
then answered by the SAME chat turn the text endpoint uses (`prepare_turn`: rewrite, cache, three layers,
gateway, conversation, query log). The answer's markdown goes to the screen as it is written
(`answer_delta`); a speech filter and sentence splitter turn the same stream into sentences that are
synthesised ahead of playback (bounded queue) and sent as paced PCM frames.

Voice that lasts `barge_in_min_speech_ms` while the assistant is transcribing, thinking or speaking
cancels everything in flight: the model stream is closed (the partial answer is stored, nothing is
cached), queued audio is dropped, and the new utterance is captured from its first syllable.
"""
import asyncio
import contextlib
import json
import logging
import time
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from fastapi import HTTPException

from app.api.chat import ChatContext, _normalize_domains, _validate_domains, prepare_turn
from app.ratelimit.edge import request_ip
from app.ratelimit.errors import RateLimited, RateLimitUnavailable
from app.services import conversations as conv
from app.services.query_log import generate_query_id
from app.voice.audio import chunk_pcm
from app.voice.metrics import UtteranceMetrics
from app.voice.protocol import (
    CLOSE_BAD_REQUEST, CLOSE_RATE_LIMITED, CLOSE_TOO_BIG, PROTOCOL_VERSION, ProtocolError, parse_start,
)
from app.voice.segmenter import Segmenter, UtteranceReady, VadChange
from app.voice.sentences import SentenceSplitter
from app.voice.speech_text import SpeechTextFilter
from app.voice.stt import AllSTTEnginesFailed
from app.voice.tts import AllTTSEnginesFailed

logger = logging.getLogger(__name__)

CAP_SENTENCE = "The rest is on screen."
START_TIMEOUT_S = 10.0


class State(str, Enum):
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    THINKING = "thinking"
    SPEAKING = "speaking"
    INTERRUPTED = "interrupted"


class Disconnected(Exception):
    """The client went away."""


@dataclass
class Frame:
    kind: str            # "text" | "bytes"
    data: str | bytes


class Transport(Protocol):
    async def send_json(self, data: dict) -> None: ...
    async def send_bytes(self, data: bytes) -> None: ...
    async def receive(self) -> Frame: ...                       # raises Disconnected
    async def close(self, code: int, reason: str = "") -> None: ...


class SessionClosed(Exception):
    def __init__(self, code: int, reason: str = ""):
        super().__init__(reason)
        self.code = code
        self.reason = reason


@dataclass
class AudioItem:
    index: int
    text: str
    pcm: bytes
    rate: int
    cache_hit: bool


class VoiceSession:
    def __init__(self, *, request, identity, services, transport: Transport, now=time.monotonic, sleep=asyncio.sleep):
        self.request = request                    # the WebSocket (has .app.state, .client, .headers)
        self.state_app = request.app.state
        self.identity = identity
        self.services = services
        self.cfg = services.config
        self.transport = transport
        self.now = now
        self.sleep = sleep
        self.session_id = uuid.uuid4().hex
        self.state = State.LISTENING
        self.segmenter = Segmenter(services.new_vad(), self.cfg.vad)
        self.conversation: dict | None = None
        self.domains: list[str] | None = None
        self.metrics_history: list[dict] = []
        self._turn_task: asyncio.Task | None = None
        self._interrupting = False
        self._final: dict | None = None
        self._guest_ip = request_ip(request) if identity.kind == "guest" else None
        self._background: set[asyncio.Task] = set()      # fire-and-forget bookkeeping (voice metrics -> query log)
        self._closed = False
        self._warned_odd_frame = False

    # ------------------------------------------------------------------ sending
    async def _send(self, payload: dict) -> None:
        if self._closed:
            return
        try:
            await self.transport.send_json(payload)
        except Exception:
            self._closed = True

    async def _send_audio(self, data: bytes) -> None:
        if self._closed:
            raise asyncio.CancelledError
        await self.transport.send_bytes(data)

    async def _error(self, code: str, message: str, **extra) -> None:
        await self._send({"type": "error", "code": code, "message": message, **extra})

    # ------------------------------------------------------------------ lifecycle
    async def run(self) -> None:
        """Drive the session until the client leaves or a limit closes it. Never raises for normal endings."""
        try:
            await self._handshake()
            await self._main_loop()
        except SessionClosed as closed:
            await self._close(closed.code, closed.reason)
        except Disconnected:
            pass
        except Exception:
            logger.exception("Voice session failed")
            await self._error("internal", "The voice session hit an unexpected problem.")
            await self._close(1011, "internal error")
        finally:
            await self._cancel_turn()

    async def _close(self, code: int, reason: str = "") -> None:
        if not self._closed:
            self._closed = True
            with contextlib.suppress(Exception):
                await self.transport.close(code, reason[:120])

    async def _handshake(self) -> None:
        if not await self.services.wait_ready():
            await self._error("voice_unavailable", "Speech models are not ready. Try again in a moment.")
            raise SessionClosed(4503, "voice unavailable")
        try:
            frame = await asyncio.wait_for(self.transport.receive(), START_TIMEOUT_S)
        except asyncio.TimeoutError:
            await self._error("start_timeout", "Send a start message first.")
            raise SessionClosed(CLOSE_BAD_REQUEST, "no start message")
        try:
            if frame.kind != "text":
                raise ProtocolError("not_started", "Send a start message before audio.")
            try:
                msg = json.loads(frame.data)
            except ValueError:
                raise ProtocolError("bad_json", "Control messages are JSON.")
            if not isinstance(msg, dict) or msg.get("type") != "start":
                raise ProtocolError("not_started", "The first message must be {\"type\": \"start\", ...}.")
            params = parse_start(msg, self.cfg.input.sample_rate)
            self.domains = _normalize_domains(params.domains)
            try:
                _validate_domains(self.domains, getattr(self.state_app, "ambiguity_config", None))
            except HTTPException:
                raise ProtocolError("bad_domains", "Unknown domain.")
            if params.conversation_id:
                doc = await conv.get_owned(self.state_app.mongodb, self.identity, params.conversation_id)
                if doc is None:                                    # someone else's looks exactly like a missing one
                    raise ProtocolError("conversation_not_found", "No such conversation.")
                self.conversation = doc
        except ProtocolError as err:
            await self._error(err.code, err.message)
            raise SessionClosed(CLOSE_BAD_REQUEST, err.code)

        await self._check_voice_seconds()
        await self._send({
            "type": "ready", "v": PROTOCOL_VERSION,
            "input": {"sample_rate": self.cfg.input.sample_rate, "format": self.cfg.input.format, "frame_ms": self.cfg.input.frame_ms,
                      "max_frame_bytes": self.cfg.input.max_frame_bytes},
            "output": {"sample_rate": self.services.tts.sample_rate, "format": "pcm_s16le", "chunk_ms": self.cfg.answer.output_chunk_ms},
            "limits": {"idle_timeout_s": self.cfg.session.idle_timeout_s, "max_session_s": self.cfg.session.max_session_s},
            "conversation_id": self.conversation["_id"] if self.conversation else None,
        })

    async def _check_voice_seconds(self) -> None:
        limiter = getattr(self.state_app, "limiter", None)
        if limiter is None:
            return
        try:
            await limiter.check_voice_seconds(self.identity, self._guest_ip)
        except RateLimited as exc:
            await self._error("voice_limit", "Today's voice allowance is used up.", retry_after_s=round(exc.retry_after_s))
            raise SessionClosed(CLOSE_RATE_LIMITED, json.dumps({"retry_after_s": round(exc.retry_after_s)}))
        except RateLimitUnavailable:
            await self._error("unavailable", "Voice is temporarily unavailable.")
            raise SessionClosed(4503, "limiter unavailable")

    async def _main_loop(self) -> None:
        deadline = self.now() + self.cfg.session.max_session_s
        idle = self.cfg.session.idle_timeout_s
        while True:
            remaining = deadline - self.now()
            if remaining <= 0:
                await self._error("session_time_limit", "This voice session reached its maximum length.")
                raise SessionClosed(1000, "session time limit")
            try:
                frame = await asyncio.wait_for(self.transport.receive(), min(idle, remaining))
            except asyncio.TimeoutError:
                if self.now() >= deadline:
                    continue
                await self._error("idle_timeout", "The voice session was idle for too long.")
                raise SessionClosed(1000, "idle timeout")
            if frame.kind == "bytes":
                await self._on_audio(frame.data)
            else:
                await self._on_control(frame.data)

    # ------------------------------------------------------------------ input
    async def _on_control(self, raw: str) -> None:
        try:
            msg = json.loads(raw)
            kind = msg.get("type") if isinstance(msg, dict) else None
        except ValueError:
            await self._error("bad_json", "Control messages are JSON.")
            return
        if kind == "end_utterance":
            events = await asyncio.get_running_loop().run_in_executor(self.services.vad_pool, self.segmenter.end_utterance)
            for event in events:
                await self._on_segment_event(event)
        elif kind == "interrupt":
            await self._interrupt("client")
        elif kind == "stop":
            raise SessionClosed(1000, "stop")
        elif kind == "start":
            await self._error("already_started", "The session has already started.")
        else:
            await self._error("unknown_message", f"Unknown message type {kind!r}.")

    async def _on_audio(self, data: bytes) -> None:
        if len(data) > self.cfg.input.max_frame_bytes:
            raise SessionClosed(CLOSE_TOO_BIG, "frame too large")
        if len(data) % 2:
            if not self._warned_odd_frame:
                self._warned_odd_frame = True
                await self._error("bad_audio", "Audio frames must hold whole 16-bit samples.")
            return
        events = await asyncio.get_running_loop().run_in_executor(self.services.vad_pool, self.segmenter.feed, data)
        for event in events:
            await self._on_segment_event(event)
        await self._maybe_barge_in()

    async def _on_segment_event(self, event) -> None:
        if isinstance(event, VadChange):
            await self._send({"type": "vad", "speaking": event.speaking})
        elif isinstance(event, UtteranceReady):
            await self._on_utterance(event)

    async def _maybe_barge_in(self) -> None:
        if self._busy and self.segmenter.voiced_run_ms >= self.cfg.vad.barge_in_min_speech_ms:
            await self._interrupt("speech")

    @property
    def _busy(self) -> bool:
        return self._turn_task is not None and not self._turn_task.done()

    async def _on_utterance(self, utt: UtteranceReady) -> None:
        detected = self.now()
        endpoint_ms = max(0.0, self.segmenter.stream_ms - utt.last_voiced_ms)
        speech_end = detected - endpoint_ms / 1000
        if self._busy:
            if utt.speech_ms < self.cfg.vad.barge_in_min_speech_ms:
                return                                   # too short to be a deliberate interruption: noise
            await self._interrupt("speech")
        await self._check_voice_seconds()
        self._turn_task = asyncio.create_task(self._process(utt, speech_end, detected, endpoint_ms))

    # ------------------------------------------------------------------ barge-in
    async def _interrupt(self, reason: str) -> None:
        task = self._turn_task
        if task is None or task.done() or self._interrupting:
            return
        self._interrupting = True
        try:
            self.state = State.INTERRUPTED
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            await self._send({"type": "interrupted", "reason": reason})
        finally:
            self._interrupting = False
            self.state = State.LISTENING

    async def _cancel_turn(self) -> None:
        task = self._turn_task
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    # ------------------------------------------------------------------ one utterance
    async def _process(self, utt: UtteranceReady, speech_end: float, detected: float, endpoint_ms: float) -> None:
        m = UtteranceMetrics(speech_end=speech_end, detected=detected, audio_ms=utt.audio_ms, endpoint_ms=endpoint_ms)
        ctx: ChatContext | None = None
        turn = None
        interrupted = False
        finished = False
        try:
            self.state = State.TRANSCRIBING
            t = self.now()
            try:
                transcript = await self.services.stt.transcribe(utt.pcm, self.cfg.input.sample_rate)
            except AllSTTEnginesFailed as exc:
                logger.warning("%s", exc)
                await self._error("stt_unavailable", "Speech recognition is unavailable right now.")
                return
            m.stt_ms = (self.now() - t) * 1000
            m.stt_model = transcript.model
            await self._send({"type": "transcript", "text": transcript.text, "final": True,
                              "stt_model": transcript.model, "audio_ms": round(utt.audio_ms)})
            limiter = getattr(self.state_app, "limiter", None)
            if limiter is not None:
                await limiter.add_voice_seconds(self.identity, utt.audio_ms / 1000, self._guest_ip)
            text = transcript.text.strip()
            if not text:
                return                                     # nothing was said: back to listening, no model call

            ctx = ChatContext(self.request, self.identity, generate_query_id())
            ctx.original_query = text
            ctx.domains = self.domains
            ctx.conversation = self.conversation
            ctx.extra_log = {"channel": "voice"}
            self.state = State.THINKING
            t = self.now()
            try:
                await ctx.admit()
            except RateLimited as exc:
                ctx = None                                 # nothing was admitted: nothing to release
                await self._error("rate_limited", "Too many questions right now.", scope=exc.scope, retry_after_s=round(exc.retry_after_s, 1))
                return
            except RateLimitUnavailable:
                ctx = None
                await self._error("unavailable", "Voice is temporarily unavailable.")
                return
            m.admission_ms = (self.now() - t) * 1000

            try:
                turn = await prepare_turn(self.request, self.domains, ctx, style="voice", max_words=self.cfg.answer.max_spoken_words)
            except HTTPException as exc:
                await self._error("answer_unavailable", str(exc.detail))
                return
            self.conversation = ctx.conversation
            m.rewrite_ms = turn.timings.get("rewrite_ms")
            m.retrieval_ms = turn.timings.get("retrieval_ms")
            m.cache_ms = turn.timings.get("cache_ms")
            m.llm_first_token_ms = turn.timings.get("llm_first_token_ms")
            m.layer = turn.layer
            await self._send({
                "type": "meta", "conversation_id": ctx.conversation["_id"] if ctx.conversation else None,
                "message_id": ctx.query_id, "query_id": ctx.query_id, "rewritten_query": ctx.rewritten_query,
            })
            await self._speak(turn, m)
            m.finish(self.now())
            final = self._final or {}
            await self._send({"type": "metrics", **m.as_dict()})
            await self._send({"type": "done", "query_id": ctx.query_id, "partial": bool(final.get("partial")),
                              "gateway": final.get("gateway")})
        except asyncio.CancelledError:
            interrupted = True
            m.interrupted = True
            raise
        finally:
            # Runs on completion, error and interruption; every await below is a short, local one.
            with contextlib.suppress(BaseException):
                if turn is not None:
                    await turn.events.aclose()
            if turn is not None and interrupted:
                with contextlib.suppress(BaseException):
                    await turn.abort()
            if ctx is not None and not finished:
                finished = True
                with contextlib.suppress(BaseException):
                    if turn is not None:
                        await turn.finish(interrupted)
                    else:
                        await ctx.finish("refusal", False)
            if ctx is not None and turn is not None:
                task = asyncio.create_task(self._log_voice_metrics(ctx, m))
                self._background.add(task)
                task.add_done_callback(self._background.discard)
            self.metrics_history.append(m.as_dict())
            self.state = State.LISTENING

    async def _log_voice_metrics(self, ctx: ChatContext, m: UtteranceMetrics) -> None:
        """Attach the latency breakdown to the query-log row once that row exists."""
        try:
            await asyncio.wait_for(ctx.logged.wait(), 5)
            await self.state_app.mongodb["query_log"].update_one({"query_id": ctx.query_id}, {"$set": {"voice": m.as_dict()}})
        except Exception:
            logger.warning("Could not store voice metrics for %s", ctx.query_id, exc_info=True)

    # ------------------------------------------------------------------ speaking
    async def _speak(self, turn, m: UtteranceMetrics) -> None:
        """Model text -> screen, and -> sentences -> synthesised audio -> paced frames. Cancelling this cancels all of it."""
        # Both queues are bounded, so the model is read only as fast as speech needs it: at most a few
        # sentences ahead (this queue, the one being synthesised, the audio queue, the one being sent).
        # An interruption then usually finds the answer unfinished (stored as partial) and the model stream
        # is closed instead of having produced the whole answer for nothing.
        sentence_q: asyncio.Queue = asyncio.Queue(maxsize=self.cfg.answer.queue_size)
        audio_q: asyncio.Queue = asyncio.Queue(maxsize=self.cfg.answer.queue_size)
        tasks = [
            asyncio.create_task(self._produce(turn, sentence_q, m)),
            asyncio.create_task(self._synthesize(sentence_q, audio_q, m)),
            asyncio.create_task(self._deliver(audio_q, m)),
        ]
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _produce(self, turn, sentence_q: asyncio.Queue, m: UtteranceMetrics) -> None:
        filt = SpeechTextFilter()
        splitter = SentenceSplitter(
            self.cfg.answer.first_chunk_min_words, self.cfg.answer.force_split_chars, self.cfg.answer.first_chunk_max_words,
        )
        cap_words = round(self.cfg.answer.max_spoken_words * 1.25)   # a model (or a canned answer) that ignores the length rule
        spoken_words, queued, capped = 0, 0, False
        started = self.now()
        first_token_at: float | None = None

        async def enqueue(sentences: list[str]) -> None:
            nonlocal spoken_words, queued, capped
            for sentence in sentences:
                if capped:
                    return
                words = len(sentence.split())
                if queued and spoken_words + words > cap_words:
                    capped = True
                    sentence = CAP_SENTENCE
                spoken_words += words
                queued += 1
                if queued == 1:
                    m.first_sentence_ready_ms = (self.now() - (first_token_at or started)) * 1000
                await sentence_q.put(sentence)

        # Retrieval is finished before the first token, so the sources go out now, not at the end.
        early_sources, early_retrieval, early_gateway = turn.snapshot()
        await self._send({"type": "sources", "sources": early_sources, "retrieval": early_retrieval,
                          "gateway": early_gateway, "cached": turn.layer == "cache", "partial": False})
        final = None
        async for event in turn.events:
            if event.get("done"):
                final = event
                if event.get("error"):
                    await self._error("generation_interrupted", "The answer was cut short.")
                continue
            token = event.get("token", "")
            if not token:
                continue
            if first_token_at is None:
                first_token_at = self.now()
                turn.tokens_seen = True
            await self._send({"type": "answer_delta", "text": token})
            await enqueue(splitter.feed(filt.feed(token)))
        await enqueue(splitter.feed(filt.flush()) + splitter.flush())
        m.cached = bool(final and final.get("cached"))
        self._final = final
        await sentence_q.put(None)

    async def _synthesize(self, sentence_q: asyncio.Queue, audio_q: asyncio.Queue, m: UtteranceMetrics) -> None:
        index = 0
        failed = False
        try:
            while True:
                sentence = await sentence_q.get()
                if sentence is None:
                    break
                if failed:
                    continue                      # keep draining so the model side is never left blocked on a full queue
                t = self.now()
                try:
                    pcm, rate, hit = await self.services.tts.synthesize(sentence)
                except AllTTSEnginesFailed as exc:
                    logger.warning("%s", exc)
                    await self._error("tts_unavailable", "Speech synthesis is unavailable; the answer is on screen.")
                    failed = True
                    continue
                if index == 0:
                    m.tts_first_chunk_ms = (self.now() - t) * 1000
                    m.tts_cache_hit = hit
                await audio_q.put(AudioItem(index, sentence, pcm, rate, hit))     # blocks while 2 sentences wait: no racing ahead
                index += 1
        finally:
            await audio_q.put(None)

    async def _deliver(self, audio_q: asyncio.Queue, m: UtteranceMetrics) -> None:
        chunk_ms = self.cfg.answer.output_chunk_ms
        lead_s = self.cfg.answer.audio_lead_ms / 1000
        play_start, sent_s = self.now(), 0.0
        while True:
            item = await audio_q.get()
            if item is None:
                return
            now = self.now()
            if now > play_start + sent_s:                    # the client ran dry: playback restarts now, no catching up in a burst
                play_start, sent_s = now, 0.0
            await self._send({"type": "sentence", "index": item.index, "text": item.text})
            await self._send({"type": "audio_start", "index": item.index, "sample_rate": item.rate, "format": "pcm_s16le"})
            for chunk in chunk_pcm(item.pcm, item.rate, chunk_ms):
                wait = play_start + max(0.0, sent_s - lead_s) - self.now()
                if wait > 0:
                    await self.sleep(wait)
                await self._send_audio(chunk)
                if m.first_audio is None:
                    m.mark_first_audio(self.now())
                    self.state = State.SPEAKING
                sent_s += len(chunk) / 2 / item.rate
            await self._send({"type": "audio_end", "index": item.index})
