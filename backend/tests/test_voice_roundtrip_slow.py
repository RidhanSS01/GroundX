"""Real models, end to end through the voice building blocks: text -> Kokoro speech -> Silero segmentation ->
local Whisper -> text. Slow (loads three models): run with RUN_SLOW=1."""
import re
from pathlib import Path

import pytest

from app.voice.audio import resample
from app.voice.config import load_voice_config
from app.voice.segmenter import Segmenter, UtteranceReady
from app.voice.stt import LocalWhisperSTT
from app.voice.tts import KokoroTTS
from app.voice.vad import SileroVAD

ROOT = Path(__file__).resolve().parents[2]
SAID = "what is binary search"
FRAME = 640


def words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9' ]+", " ", text.lower()).split()


@pytest.mark.slow
@pytest.mark.asyncio
async def test_a_spoken_question_survives_synthesis_segmentation_and_recognition():
    cfg = load_voice_config(str(ROOT / "config" / "voice.yaml"))
    tts = KokoroTTS(cfg.tts.engines["kokoro"], ROOT)
    speech_24k = await tts.synthesize(SAID)
    await tts.aclose()
    speech = resample(speech_24k, tts.sample_rate, 16000)
    assert len(speech) / 32000 > 0.5                                    # it made some audio

    stream = b"\x00\x00" * 8000 + speech + b"\x00\x00" * 16000          # 0.5 s of quiet, the question, 1 s of quiet
    seg = Segmenter(SileroVAD(), cfg.vad)
    events = [e for i in range(0, len(stream), FRAME) for e in seg.feed(stream[i:i + FRAME])]
    utterances = [e for e in events if isinstance(e, UtteranceReady)]
    assert len(utterances) == 1                                         # Silero found exactly one utterance
    utt = utterances[0]
    assert utt.speech_ms >= cfg.vad.min_speech_ms

    stt = LocalWhisperSTT(cfg.stt.engines["local-whisper"])
    transcript = await stt.transcribe(utt.pcm, 16000)
    await stt.aclose()
    assert words(transcript.text) == words(SAID), transcript.text
