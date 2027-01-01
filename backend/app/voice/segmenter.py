"""Turn a stream of 20 ms PCM frames into utterances.

Pure and synchronous (the caller runs it off the event loop). It re-chunks the incoming frames into
the windows the VAD needs, keeps a pre-roll so the first syllable is not cut, and decides:

- speech *starts* once voice has lasted `min_speech_ms` (so a cough or a click never starts one),
- the utterance *ends* after `end_silence_ms` of silence, at `max_utterance_s`, or on `end_utterance()`,
- an utterance with less than `min_speech_ms` of voice is dropped.

Time is measured in samples (stream time), not wall-clock time, so it is exactly reproducible in tests.
While the assistant is busy the session keeps feeding audio and watches `voiced_run_ms`: voice that
lasts `barge_in_min_speech_ms` is an interruption, and because the segmenter has been recording all
along (with its pre-roll) the interrupting utterance is complete from its first syllable.
"""
from collections import deque
from dataclasses import dataclass

import numpy as np

from app.voice.config import VadConfig
from app.voice.vad import SAMPLE_RATE, WINDOW_SAMPLES, VADEngine

WINDOW_BYTES = WINDOW_SAMPLES * 2
WINDOW_MS = WINDOW_SAMPLES * 1000 / SAMPLE_RATE         # 32 ms
# A dip this long inside a word (a plosive, a breath) does not break a voiced run.
GAP_TOLERANCE_WINDOWS = 3
# How much trailing silence is kept at the end of an utterance (recognisers like a little).
TRAILING_KEEP_MS = 200


@dataclass(frozen=True)
class VadChange:
    speaking: bool
    at_ms: float


@dataclass(frozen=True)
class UtteranceReady:
    pcm: bytes
    speech_ms: float          # voiced time inside it
    start_ms: float           # stream time of the first byte (including pre-roll)
    end_ms: float
    reason: str               # "silence" | "max_length" | "push_to_talk"
    last_voiced_ms: float = 0.0   # stream time at the end of the last voiced window: the real end of speech

    @property
    def audio_ms(self) -> float:
        return len(self.pcm) / 2 * 1000 / SAMPLE_RATE


Event = VadChange | UtteranceReady


class Segmenter:
    def __init__(self, vad: VADEngine, cfg: VadConfig):
        self.vad = vad
        self.cfg = cfg
        self._pre_roll_windows = max(0, round(cfg.pre_roll_ms / WINDOW_MS))
        self._min_speech_windows = max(1, round(cfg.min_speech_ms / WINDOW_MS))
        self._end_silence_windows = max(1, round(cfg.end_silence_ms / WINDOW_MS))
        self._max_windows = int(cfg.max_utterance_s * 1000 / WINDOW_MS)
        self.reset()

    def reset(self) -> None:
        self.vad.reset()
        self._pending = b""                     # bytes that do not fill a window yet
        self._recent: deque[bytes] = deque(maxlen=self._pre_roll_windows)
        self._windows: list[bytes] = []         # the utterance being recorded (pre-roll + candidate + speech)
        self._voiced = 0                        # voiced windows in it
        self._run = 0                           # current contiguous voiced windows (gaps tolerated)
        self._gap = 0                           # silent windows in the current dip / trailing silence
        self._speaking = False
        self._index = 0                         # windows consumed so far (stream clock)
        self._last_voiced_index = 0             # stream index just after the last voiced window
        self._start_index = 0                   # stream index of _windows[0]

    # -- state the session reads ---------------------------------------------------------
    @property
    def speaking(self) -> bool:
        return self._speaking

    @property
    def voiced_run_ms(self) -> float:
        """Length of the voice run in progress (0 when silent): what barge-in thresholds look at."""
        return self._run * WINDOW_MS if self._windows else 0.0

    @property
    def stream_ms(self) -> float:
        return self._index * WINDOW_MS

    # -- input -------------------------------------------------------------------------------
    def feed(self, pcm: bytes) -> list[Event]:
        events: list[Event] = []
        data = self._pending + pcm
        usable = len(data) - len(data) % WINDOW_BYTES
        self._pending = data[usable:]
        for offset in range(0, usable, WINDOW_BYTES):
            events.extend(self._window(data[offset:offset + WINDOW_BYTES]))
        return events

    def end_utterance(self) -> list[Event]:
        """Push-to-talk: the client says the utterance is over. Whatever was recorded is finished now."""
        events: list[Event] = []
        if self._pending and self._windows:
            self._windows.append(self._pending.ljust(WINDOW_BYTES, b"\x00"))
        self._pending = b""
        if self._windows and self._voiced >= self._min_speech_windows:
            events.extend(self._finish("push_to_talk"))
        else:
            self._discard()
        return events

    # -- internals ---------------------------------------------------------------------------
    def _window(self, raw: bytes) -> list[Event]:
        events: list[Event] = []
        samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        voiced = self.vad.probability(samples) >= self.cfg.threshold
        self._index += 1

        if not self._windows:                                   # idle: waiting for a voice to appear
            if not voiced:
                self._recent.append(raw)
                return events
            self._start_index = self._index - 1 - len(self._recent)
            self._windows = list(self._recent) + [raw]
            self._recent.clear()
            self._voiced, self._run, self._gap = 1, 1, 0
            self._last_voiced_index = self._index
        else:
            self._windows.append(raw)
            if voiced:
                self._voiced += 1
                self._run += 1
                self._gap = 0
                self._last_voiced_index = self._index
            else:
                self._gap += 1
                if self._speaking:
                    pass                                         # trailing silence: counted against end_silence
                elif self._gap > GAP_TOLERANCE_WINDOWS:          # a candidate that did not last: a click or a cough
                    self._abandon_candidate()
                    return events
                if self._gap > GAP_TOLERANCE_WINDOWS:
                    self._run = 0

        if not self._speaking and self._run >= self._min_speech_windows:
            self._speaking = True
            events.append(VadChange(True, (self._index - self._run) * WINDOW_MS))

        if self._speaking:
            if self._gap >= self._end_silence_windows:
                events.extend(self._finish("silence"))
            elif len(self._windows) >= self._max_windows:
                events.extend(self._finish("max_length"))
        elif len(self._windows) >= self._max_windows:
            self._discard()
        return events

    def _abandon_candidate(self) -> None:
        keep = self._windows[-self._pre_roll_windows:] if self._pre_roll_windows else []
        self._recent.clear()
        self._recent.extend(keep)
        self._windows, self._voiced, self._run, self._gap = [], 0, 0, 0

    def _discard(self) -> None:
        self._windows, self._voiced, self._run, self._gap = [], 0, 0, 0
        self._speaking = False
        self._recent.clear()

    def _finish(self, reason: str) -> list[Event]:
        windows = self._windows
        trim = max(0, self._gap - round(TRAILING_KEEP_MS / WINDOW_MS)) if reason == "silence" else 0
        if trim:
            windows = windows[:-trim]
        end_ms = (self._start_index + len(windows)) * WINDOW_MS
        event = UtteranceReady(
            pcm=b"".join(windows), speech_ms=self._voiced * WINDOW_MS,
            start_ms=self._start_index * WINDOW_MS, end_ms=end_ms, reason=reason,
            # Push-to-talk: the client said it was over, so the speech ended now.
            last_voiced_ms=(self._index if reason == "push_to_talk" else self._last_voiced_index) * WINDOW_MS,
        )
        self._windows, self._voiced, self._run, self._gap = [], 0, 0, 0
        self._speaking = False
        self._recent.clear()
        if reason == "max_length":
            self.vad.reset()
        return [VadChange(False, end_ms), event]
