"""Latency of one utterance, measured on the monotonic clock.

The headline number is time to first audio (TTFA): from the moment the person *stopped speaking* to
the first audio frame leaving the server. The moment they stopped is not the moment the server noticed
(it needs `end_silence_ms` of quiet to be sure), so both are kept: `ttfa_ms` counts from the real end
of speech, `ttfa_after_endpoint_ms` from the moment the utterance was finalised. Stage durations
(`endpoint_ms`, `stt_ms`, ...) plus `unaccounted_ms` add up to `ttfa_ms`, so nothing hides in a gap.

The real end of speech is derived from the audio's own timeline, which equals wall-clock time when the
client streams in real time (the browser and the CLI client do).
"""
from dataclasses import dataclass, field


@dataclass
class UtteranceMetrics:
    speech_end: float = 0.0                   # monotonic seconds: when the person actually stopped speaking
    detected: float = 0.0                     # monotonic seconds: when the utterance was finalised
    audio_ms: float = 0.0
    endpoint_ms: float = 0.0                  # detection delay: speech_end -> detected
    stt_ms: float | None = None
    stt_model: str | None = None
    admission_ms: float | None = None
    rewrite_ms: float | None = None
    retrieval_ms: float | None = None
    cache_ms: float | None = None
    llm_first_token_ms: float | None = None
    first_sentence_ready_ms: float | None = None   # from the first model token (or the answer start) to a sentence ready for TTS
    tts_first_chunk_ms: float | None = None
    tts_cache_hit: bool | None = None
    first_audio: float | None = None          # monotonic seconds of the first audio frame
    ttfa_ms: float | None = None
    ttfa_after_endpoint_ms: float | None = None
    total_ms: float | None = None
    layer: str | None = None
    cached: bool = False
    interrupted: bool = False
    extra: dict = field(default_factory=dict)

    def mark_first_audio(self, now: float) -> None:
        if self.first_audio is None:
            self.first_audio = now
            self.ttfa_ms = round((now - self.speech_end) * 1000)
            self.ttfa_after_endpoint_ms = round((now - self.detected) * 1000)

    def finish(self, now: float) -> None:
        self.total_ms = round((now - self.speech_end) * 1000)

    @property
    def unaccounted_ms(self) -> int | None:
        if self.ttfa_ms is None:
            return None
        parts = [self.endpoint_ms, self.stt_ms, self.admission_ms, self.rewrite_ms, self.cache_ms, self.retrieval_ms,
                 self.llm_first_token_ms, self.first_sentence_ready_ms, self.tts_first_chunk_ms]
        return round(self.ttfa_ms - sum(p for p in parts if p))

    def as_dict(self) -> dict:
        out = {
            "speech_end": round(self.speech_end, 3), "audio_ms": round(self.audio_ms), "endpoint_ms": round(self.endpoint_ms),
            "stt_ms": _r(self.stt_ms), "stt_model": self.stt_model, "admission_ms": _r(self.admission_ms),
            "rewrite_ms": _r(self.rewrite_ms), "retrieval_ms": _r(self.retrieval_ms), "cache_ms": _r(self.cache_ms),
            "llm_first_token_ms": _r(self.llm_first_token_ms), "first_sentence_ready_ms": _r(self.first_sentence_ready_ms),
            "tts_first_chunk_ms": _r(self.tts_first_chunk_ms), "tts_cache_hit": self.tts_cache_hit,
            "ttfa_ms": self.ttfa_ms, "ttfa_after_endpoint_ms": self.ttfa_after_endpoint_ms,
            "unaccounted_ms": self.unaccounted_ms, "total_ms": self.total_ms,
            "layer": self.layer, "cached": self.cached, "interrupted": self.interrupted,
        }
        out.update(self.extra)
        return out


def _r(value):
    return None if value is None else round(value)
