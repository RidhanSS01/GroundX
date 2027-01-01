"""Load and validate config/voice.yaml. Anything wrong stops startup with the field named."""
from dataclasses import dataclass
from pathlib import Path

import yaml

KNOWN_VAD = {"silero", "fake"}
KNOWN_STT = {"groq-whisper", "local-whisper", "fake"}
KNOWN_TTS = {"kokoro", "fake"}
TOP_LEVEL = {"input", "vad", "stt", "tts", "answer", "session"}


class VoiceConfigError(ValueError):
    pass


def _section(raw: dict, name: str, allowed: set[str], required: set[str] | None = None) -> dict:
    sec = raw.get(name)
    if not isinstance(sec, dict):
        raise VoiceConfigError(f"voice.yaml: '{name}' must be a mapping")
    unknown = set(sec) - allowed
    if unknown:
        raise VoiceConfigError(f"voice.yaml: unknown key(s) in '{name}': {sorted(unknown)} (allowed: {sorted(allowed)})")
    missing = (required or set()) - set(sec)
    if missing:
        raise VoiceConfigError(f"voice.yaml: '{name}' is missing {sorted(missing)}")
    return sec


def _num(sec: dict, name: str, key: str, *, lo: float | None = None, hi: float | None = None,
         integer: bool = False, lo_open: bool = False):
    value = sec.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise VoiceConfigError(f"voice.yaml: {name}.{key} must be a number, got {value!r}")
    if integer and int(value) != value:
        raise VoiceConfigError(f"voice.yaml: {name}.{key} must be a whole number, got {value!r}")
    if lo is not None and (value <= lo if lo_open else value < lo):
        raise VoiceConfigError(f"voice.yaml: {name}.{key} must be {'>' if lo_open else '>='} {lo}, got {value!r}")
    if hi is not None and value > hi:
        raise VoiceConfigError(f"voice.yaml: {name}.{key} must be <= {hi}, got {value!r}")
    return int(value) if integer else float(value)


@dataclass(frozen=True)
class InputConfig:
    sample_rate: int
    format: str
    channels: int
    frame_ms: int
    max_frame_bytes: int

    @property
    def frame_bytes(self) -> int:
        return self.sample_rate * self.frame_ms // 1000 * 2 * self.channels


@dataclass(frozen=True)
class VadConfig:
    engine: str
    threshold: float
    min_speech_ms: int
    end_silence_ms: int
    max_utterance_s: int
    barge_in_min_speech_ms: int
    pre_roll_ms: int


@dataclass(frozen=True)
class SttConfig:
    chain: tuple[str, ...]
    engines: dict
    prompt: str = ""


@dataclass(frozen=True)
class TtsConfig:
    chain: tuple[str, ...]
    engines: dict
    cache_dir: str
    cache_max_mb: int


@dataclass(frozen=True)
class AnswerConfig:
    max_spoken_words: int
    first_chunk_min_words: int
    first_chunk_max_words: int
    force_split_chars: int
    queue_size: int
    output_chunk_ms: int
    audio_lead_ms: int


@dataclass(frozen=True)
class SessionConfig:
    idle_timeout_s: int
    max_session_s: int
    max_sessions_per_user: int


@dataclass(frozen=True)
class VoiceConfig:
    input: InputConfig
    vad: VadConfig
    stt: SttConfig
    tts: TtsConfig
    answer: AnswerConfig
    session: SessionConfig


def _chain(sec: dict, name: str, known: set[str]) -> tuple[str, ...]:
    chain = sec.get("chain")
    if not isinstance(chain, list) or not chain or not all(isinstance(c, str) for c in chain):
        raise VoiceConfigError(f"voice.yaml: {name}.chain must be a non-empty list of engine names")
    for engine in chain:
        if engine not in known:
            raise VoiceConfigError(f"voice.yaml: unknown {name} engine '{engine}' in {name}.chain (known: {sorted(known)})")
        if engine != "fake" and not isinstance(sec.get(engine), dict):
            raise VoiceConfigError(f"voice.yaml: {name}.chain lists '{engine}' but there is no '{engine}' block under {name}")
    if len(set(chain)) != len(chain):
        raise VoiceConfigError(f"voice.yaml: {name}.chain lists an engine twice")
    return tuple(chain)


def parse_voice_config(raw: dict) -> VoiceConfig:
    if not isinstance(raw, dict):
        raise VoiceConfigError("voice.yaml must be a mapping")
    unknown = set(raw) - TOP_LEVEL
    if unknown:
        raise VoiceConfigError(f"voice.yaml: unknown top-level key(s): {sorted(unknown)}")

    sec = _section(raw, "input", {"sample_rate", "format", "channels", "frame_ms", "max_frame_bytes"},
                   {"sample_rate", "format", "channels", "frame_ms", "max_frame_bytes"})
    inp = InputConfig(
        sample_rate=_num(sec, "input", "sample_rate", lo=8000, hi=48000, integer=True),
        format=str(sec["format"]),
        channels=_num(sec, "input", "channels", lo=1, hi=2, integer=True),
        frame_ms=_num(sec, "input", "frame_ms", lo=10, hi=100, integer=True),
        max_frame_bytes=_num(sec, "input", "max_frame_bytes", lo=640, hi=1_048_576, integer=True),
    )
    if inp.format != "pcm_s16le":
        raise VoiceConfigError(f"voice.yaml: input.format must be pcm_s16le, got {inp.format!r}")
    if (inp.sample_rate, inp.channels) != (16000, 1):
        raise VoiceConfigError("voice.yaml: input must be 16000 Hz mono (the VAD and speech recognition are fed 16 kHz audio)")
    if inp.sample_rate * inp.frame_ms % 1000:
        raise VoiceConfigError("voice.yaml: input.frame_ms must give a whole number of samples")

    keys = {"engine", "threshold", "min_speech_ms", "end_silence_ms", "max_utterance_s", "barge_in_min_speech_ms", "pre_roll_ms"}
    sec = _section(raw, "vad", keys, keys)
    vad = VadConfig(
        engine=str(sec["engine"]),
        threshold=_num(sec, "vad", "threshold", lo=0, hi=1, lo_open=True),
        min_speech_ms=_num(sec, "vad", "min_speech_ms", lo=32, hi=5000, integer=True),
        end_silence_ms=_num(sec, "vad", "end_silence_ms", lo=100, hi=5000, integer=True),
        max_utterance_s=_num(sec, "vad", "max_utterance_s", lo=1, hi=120, integer=True),
        barge_in_min_speech_ms=_num(sec, "vad", "barge_in_min_speech_ms", lo=32, hi=5000, integer=True),
        pre_roll_ms=_num(sec, "vad", "pre_roll_ms", lo=0, hi=2000, integer=True),
    )
    if vad.engine not in KNOWN_VAD:
        raise VoiceConfigError(f"voice.yaml: unknown vad.engine '{vad.engine}' (known: {sorted(KNOWN_VAD)})")
    if vad.threshold >= 1:
        raise VoiceConfigError("voice.yaml: vad.threshold must be below 1")

    stt_sec = raw.get("stt")
    if not isinstance(stt_sec, dict):
        raise VoiceConfigError("voice.yaml: 'stt' must be a mapping")
    unknown = set(stt_sec) - {"chain", "prompt"} - KNOWN_STT
    if unknown:
        raise VoiceConfigError(f"voice.yaml: unknown key(s) in 'stt': {sorted(unknown)}")
    stt_chain = _chain(stt_sec, "stt", KNOWN_STT)
    stt_prompt = stt_sec.get("prompt", "")
    if not isinstance(stt_prompt, str) or len(stt_prompt) > 600:
        raise VoiceConfigError("voice.yaml: stt.prompt must be a string of at most 600 characters")
    engines = {name: dict(stt_sec[name]) for name in stt_chain if name != "fake"}
    if "groq-whisper" in engines:
        g = engines["groq-whisper"]
        if not isinstance(g.get("model"), str) or not g["model"]:
            raise VoiceConfigError("voice.yaml: stt.groq-whisper.model must be a non-empty string")
        _num(g, "stt.groq-whisper", "timeout_s", lo=0, lo_open=True, hi=60)
        for key in ("rpm", "rpd", "audio_seconds_per_day"):
            _num(g, "stt.groq-whisper", key, lo=0, integer=True)
    if "local-whisper" in engines:
        lw = engines["local-whisper"]
        if not isinstance(lw.get("model"), str) or not lw["model"]:
            raise VoiceConfigError("voice.yaml: stt.local-whisper.model must be a non-empty string")
        if lw.get("compute_type") not in ("int8", "int8_float16", "float16", "float32", "default"):
            raise VoiceConfigError(f"voice.yaml: stt.local-whisper.compute_type is not valid: {lw.get('compute_type')!r}")
        _num(lw, "stt.local-whisper", "beam_size", lo=1, hi=10, integer=True)

    tts_sec = raw.get("tts")
    if not isinstance(tts_sec, dict):
        raise VoiceConfigError("voice.yaml: 'tts' must be a mapping")
    unknown = set(tts_sec) - {"chain", "cache"} - KNOWN_TTS
    if unknown:
        raise VoiceConfigError(f"voice.yaml: unknown key(s) in 'tts': {sorted(unknown)}")
    tts_chain = _chain(tts_sec, "tts", KNOWN_TTS)
    tts_engines = {name: dict(tts_sec[name]) for name in tts_chain if name != "fake"}
    if "kokoro" in tts_engines:
        k = tts_engines["kokoro"]
        for key in ("model_path", "voices_path", "voice", "lang"):
            if not isinstance(k.get(key), str) or not k[key]:
                raise VoiceConfigError(f"voice.yaml: tts.kokoro.{key} must be a non-empty string")
        _num(k, "tts.kokoro", "sample_rate", lo=8000, hi=48000, integer=True)
        _num(k, "tts.kokoro", "speed", lo=0.5, hi=2.0)
    cache = _section(tts_sec, "cache", {"dir", "max_mb"}, {"dir", "max_mb"})
    if not isinstance(cache["dir"], str) or not cache["dir"]:
        raise VoiceConfigError("voice.yaml: tts.cache.dir must be a non-empty string")
    tts = TtsConfig(
        chain=tts_chain, engines=tts_engines, cache_dir=cache["dir"],
        cache_max_mb=_num(cache, "tts.cache", "max_mb", lo=1, hi=100_000, integer=True),
    )

    keys = {"max_spoken_words", "first_chunk_min_words", "first_chunk_max_words", "force_split_chars", "queue_size", "output_chunk_ms", "audio_lead_ms"}
    sec = _section(raw, "answer", keys, keys)
    answer = AnswerConfig(
        max_spoken_words=_num(sec, "answer", "max_spoken_words", lo=10, hi=1000, integer=True),
        first_chunk_min_words=_num(sec, "answer", "first_chunk_min_words", lo=1, hi=30, integer=True),
        first_chunk_max_words=_num(sec, "answer", "first_chunk_max_words", lo=3, hi=60, integer=True),
        force_split_chars=_num(sec, "answer", "force_split_chars", lo=40, hi=2000, integer=True),
        queue_size=_num(sec, "answer", "queue_size", lo=1, hi=16, integer=True),
        output_chunk_ms=_num(sec, "answer", "output_chunk_ms", lo=10, hi=1000, integer=True),
        audio_lead_ms=_num(sec, "answer", "audio_lead_ms", lo=0, hi=5000, integer=True),
    )

    keys = {"idle_timeout_s", "max_session_s", "max_sessions_per_user"}
    sec = _section(raw, "session", keys, keys)
    session = SessionConfig(
        idle_timeout_s=_num(sec, "session", "idle_timeout_s", lo=5, hi=3600, integer=True),
        max_session_s=_num(sec, "session", "max_session_s", lo=30, hi=14400, integer=True),
        max_sessions_per_user=_num(sec, "session", "max_sessions_per_user", lo=1, hi=10, integer=True),
    )
    if answer.first_chunk_max_words < answer.first_chunk_min_words:
        raise VoiceConfigError("voice.yaml: answer.first_chunk_max_words must be >= answer.first_chunk_min_words")
    return VoiceConfig(input=inp, vad=vad, stt=SttConfig(stt_chain, engines, stt_prompt), tts=tts, answer=answer, session=session)


def load_voice_config(path: str | Path) -> VoiceConfig:
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise VoiceConfigError(f"voice.yaml is not valid YAML: {exc}") from exc
    return parse_voice_config(raw)
