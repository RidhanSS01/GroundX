"""config/voice.yaml: the shipped file is valid, and every kind of mistake stops startup with the field named."""
import copy
from pathlib import Path

import pytest
import yaml

from app.core.config import Settings
from app.ratelimit.plans import load_plans
from app.voice.config import VoiceConfigError, load_voice_config, parse_voice_config

ROOT = Path(__file__).resolve().parents[2]
RAW = yaml.safe_load((ROOT / "config" / "voice.yaml").read_text())


def mutated(path: str, value):
    raw = copy.deepcopy(RAW)
    node = raw
    keys = path.split(".")
    for k in keys[:-1]:
        node = node[k]
    if value is KeyError:
        del node[keys[-1]]
    else:
        node[keys[-1]] = value
    return raw


def test_the_shipped_file_loads_with_the_documented_defaults():
    c = load_voice_config(ROOT / "config" / "voice.yaml")
    assert c.input.frame_bytes == 640 and c.input.sample_rate == 16000
    assert c.vad.end_silence_ms == 600 and c.vad.min_speech_ms == 250 and c.vad.barge_in_min_speech_ms == 300
    assert c.stt.chain == ("groq-whisper", "local-whisper") and c.tts.chain == ("kokoro",)
    assert c.stt.engines["local-whisper"]["beam_size"] == 1
    assert c.answer.max_spoken_words == 120 and c.session.max_session_s == 900


@pytest.mark.parametrize("path,value,expect", [
    ("vad.engine", "webrtc", "unknown vad.engine"),
    ("stt.chain", ["whisperx"], "unknown stt engine"),
    ("stt.chain", [], "non-empty list"),
    ("stt.chain", ["groq-whisper", "groq-whisper"], "twice"),
    ("tts.chain", ["polly"], "unknown tts engine"),
    ("input.sample_rate", 44100, "16000 Hz mono"),
    ("input.channels", 2, "16000 Hz mono"),
    ("input.format", "pcm_f32le", "pcm_s16le"),
    ("input.frame_ms", 7, "frame_ms"),
    ("vad.threshold", 1.5, "vad.threshold"),
    ("vad.threshold", 0, "vad.threshold"),
    ("vad.threshold", "high", "must be a number"),
    ("vad.min_speech_ms", -5, "vad.min_speech_ms"),
    ("vad.end_silence_ms", 20, "vad.end_silence_ms"),
    ("vad.max_utterance_s", 0, "vad.max_utterance_s"),
    ("vad.pre_roll_ms", True, "must be a number"),
    ("vad.min_speech_ms", 250.5, "whole number"),
    ("stt.local-whisper.beam_size", 0, "beam_size"),
    ("stt.local-whisper.compute_type", "int3", "compute_type"),
    ("stt.groq-whisper.timeout_s", 0, "timeout_s"),
    ("stt.groq-whisper.rpm", -1, "rpm"),
    ("tts.kokoro.speed", 5, "speed"),
    ("tts.kokoro.voice", "", "tts.kokoro.voice"),
    ("tts.cache.max_mb", 0, "max_mb"),
    ("answer.max_spoken_words", 3, "max_spoken_words"),
    ("answer.queue_size", 0, "queue_size"),
    ("answer.first_chunk_max_words", 2, "first_chunk_max_words"),
    ("answer.first_chunk_max_words", 4, "must be >="),
    ("answer.output_chunk_ms", 0, "output_chunk_ms"),
    ("answer.audio_lead_ms", -1, "audio_lead_ms"),
    ("stt.prompt", "x" * 601, "stt.prompt"),
    ("session.max_session_s", 1, "max_session_s"),
    ("vad.engnie", 1, "unknown key"),
    ("vad.engine", KeyError, "missing"),
    ("input.max_frame_bytes", 100, "max_frame_bytes"),
])
def test_bad_values_are_rejected_naming_the_field(path, value, expect):
    with pytest.raises(VoiceConfigError, match=expect):
        parse_voice_config(mutated(path, value))


def test_unknown_top_level_key_and_non_mapping_are_rejected():
    raw = copy.deepcopy(RAW)
    raw["asr"] = {}
    with pytest.raises(VoiceConfigError, match="top-level"):
        parse_voice_config(raw)
    with pytest.raises(VoiceConfigError, match="mapping"):
        parse_voice_config(["not", "a", "mapping"])


def test_a_chain_entry_without_its_block_is_rejected():
    raw = copy.deepcopy(RAW)
    del raw["tts"]["kokoro"]
    with pytest.raises(VoiceConfigError, match="no 'kokoro' block"):
        parse_voice_config(raw)


def test_invalid_yaml_is_reported_as_a_config_error(tmp_path):
    bad = tmp_path / "voice.yaml"
    bad.write_text("vad: [unclosed")
    with pytest.raises(VoiceConfigError, match="not valid YAML"):
        load_voice_config(bad)


def test_fake_engines_need_no_blocks():
    raw = copy.deepcopy(RAW)
    raw["vad"]["engine"] = "fake"
    raw["stt"] = {"chain": ["fake"]}
    raw["tts"] = {"chain": ["fake"], "cache": raw["tts"]["cache"]}
    c = parse_voice_config(raw)
    assert c.stt.chain == ("fake",) and c.tts.engines == {}


def test_voice_seconds_are_a_plan_limit_with_admin_unlimited():
    plans = load_plans(str(ROOT / "config" / "plans.yaml"))
    assert plans.plans["guest"].voice_seconds_daily == 60
    assert plans.plans["free"].voice_seconds_daily == 900
    assert plans.plans["admin"].unlimited is True


def test_fake_voice_mode_is_refused_in_prod_and_unknown_modes_are_rejected():
    from pydantic import ValidationError
    with pytest.raises(ValidationError, match="not allowed"):
        Settings(VOICE_MODE="fake", ENV="prod")
    with pytest.raises(ValidationError):
        Settings(VOICE_MODE="mock")
    assert Settings(VOICE_MODE="fake", ENV="dev").VOICE_MODE == "fake"
    assert Settings().VOICE_MODE == "real"
