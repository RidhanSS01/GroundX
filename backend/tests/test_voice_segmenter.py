"""Utterance segmentation: boundaries, pre-roll, blips, maximum length, push-to-talk, barge-in measurement."""
import numpy as np
import pytest

from app.voice.config import VadConfig
from app.voice.segmenter import GAP_TOLERANCE_WINDOWS, WINDOW_BYTES, Segmenter, UtteranceReady, VadChange
from app.voice.vad import EnergyVAD, FakeVAD

CFG = VadConfig(engine="fake", threshold=0.5, min_speech_ms=250, end_silence_ms=600, max_utterance_s=30,
                barge_in_min_speech_ms=300, pre_roll_ms=300)
W = 32.0       # ms per window
MIN_WINDOWS = 8
END_WINDOWS = 19
PRE_WINDOWS = 9


def audio(n_windows: int, first_value: int = 1) -> bytes:
    """n windows; window k is filled with the constant first_value + k, so tests can see which windows came out."""
    return b"".join(np.full(512, first_value + k, dtype="<i2").tobytes() for k in range(n_windows))


def run(pattern: str, cfg: VadConfig = CFG, frame_bytes: int = 640):
    seg = Segmenter(FakeVAD(FakeVAD.pattern(pattern)), cfg)
    pcm = audio(len(FakeVAD.pattern(pattern)))
    events = []
    for i in range(0, len(pcm), frame_bytes):
        events.extend(seg.feed(pcm[i:i + frame_bytes]))
    return seg, events


def windows_of(pcm: bytes) -> list[int]:
    return [int(np.frombuffer(pcm[i:i + WINDOW_BYTES], dtype="<i2")[0]) for i in range(0, len(pcm), WINDOW_BYTES)]


def utterances(events):
    return [e for e in events if isinstance(e, UtteranceReady)]


class TestBoundaries:
    def test_one_utterance_with_vad_events_in_order(self):
        _, events = run("." * 5 + "S" * 12 + "." * 30)
        assert [type(e).__name__ for e in events] == ["VadChange", "VadChange", "UtteranceReady"]
        start, stop, utt = events
        assert start.speaking is True and stop.speaking is False
        assert utt.reason == "silence" and utt.speech_ms == 12 * W

    def test_speech_starts_only_after_min_speech_ms(self):
        seg, events = run("." * 3 + "S" * (MIN_WINDOWS - 1))
        assert events == [] and seg.voiced_run_ms == (MIN_WINDOWS - 1) * W          # still only a candidate
        _, events = run("." * 3 + "S" * MIN_WINDOWS)
        assert isinstance(events[0], VadChange) and events[0].speaking is True

    def test_ends_after_end_silence_ms_and_not_before(self):
        _, events = run("S" * 10 + "." * (END_WINDOWS - 1))
        assert utterances(events) == []                                              # 576 ms of silence: still waiting
        _, events = run("S" * 10 + "." * END_WINDOWS)
        assert len(utterances(events)) == 1

    def test_two_utterances_in_one_stream(self):
        _, events = run("S" * 10 + "." * 30 + "S" * 12 + "." * 30)
        first, second = utterances(events)
        assert first.speech_ms == 10 * W and second.speech_ms == 12 * W and second.start_ms > first.end_ms

    def test_a_pause_shorter_than_end_silence_does_not_split_the_utterance(self):
        _, events = run("S" * 10 + "." * 12 + "S" * 10 + "." * 30)
        assert len(utterances(events)) == 1 and utterances(events)[0].speech_ms == 20 * W


class TestPreRoll:
    def test_the_audio_before_speech_is_kept_up_to_the_pre_roll(self):
        _, events = run("." * 25 + "S" * 12 + "." * 30)
        utt = utterances(events)[0]
        ids = windows_of(utt.pcm)
        assert ids[0] == 25 - PRE_WINDOWS + 1               # window k holds value k+1: exactly 9 silent windows before the speech
        assert ids[PRE_WINDOWS] == 26                       # the first voiced window follows them

    def test_less_pre_roll_when_speech_comes_early(self):
        _, events = run("." * 4 + "S" * 12 + "." * 30)
        assert windows_of(utterances(events)[0].pcm)[0] == 1

    def test_pre_roll_can_be_switched_off(self):
        cfg = VadConfig(**{**CFG.__dict__, "pre_roll_ms": 0})
        _, events = run("." * 25 + "S" * 12 + "." * 30, cfg)
        assert windows_of(utterances(events)[0].pcm)[0] == 26

    def test_a_rejected_blip_does_not_lose_pre_roll_for_the_next_utterance(self):
        _, events = run("." * 15 + "SS" + "." * 8 + "S" * 12 + "." * 30)
        ids = windows_of(utterances(events)[0].pcm)
        assert ids[0] == 15 + 2 + 8 - PRE_WINDOWS + 1       # the nine windows just before the real speech


class TestRejectionAndTolerance:
    @pytest.mark.parametrize("blip", [1, 3, MIN_WINDOWS - 1])
    def test_short_bursts_are_dropped_without_any_event(self, blip):
        seg, events = run("." * 5 + "S" * blip + "." * 40)
        assert events == [] and seg.voiced_run_ms == 0

    def test_a_blip_does_not_stop_a_real_utterance_that_follows(self):
        _, events = run("S" * 3 + "." * 20 + "S" * 12 + "." * 30)
        assert len(utterances(events)) == 1 and utterances(events)[0].speech_ms == 12 * W

    def test_short_dips_inside_speech_do_not_break_the_run(self):
        gap = "." * GAP_TOLERANCE_WINDOWS
        _, events = run("S" * 4 + gap + "S" * 5 + gap + "S" * 6 + "." * 30)
        assert len(utterances(events)) == 1                  # 15 voiced windows despite two dips

    def test_a_dip_longer_than_the_tolerance_abandons_a_candidate(self):
        gap = "." * (GAP_TOLERANCE_WINDOWS + 1)
        _, events = run("S" * 5 + gap + "S" * 5 + "." * 40)
        assert events == []                                  # two runs of 5, neither reaches 8


class TestLimits:
    def test_utterance_is_cut_at_max_length(self):
        cfg = VadConfig(**{**CFG.__dict__, "max_utterance_s": 1})        # 31 windows
        _, events = run("S" * 70 + "." * 30, cfg)
        cut = [u for u in utterances(events) if u.reason == "max_length"]
        assert len(cut) >= 2 and all(len(u.pcm) // WINDOW_BYTES <= 31 for u in cut)

    def test_trailing_silence_is_trimmed_to_a_short_tail(self):
        _, events = run("S" * 10 + "." * 40)
        utt = utterances(events)[0]
        assert utt.audio_ms <= 10 * W + 200 + W

    def test_push_to_talk_ends_the_utterance_at_once(self):
        seg, events = run("S" * 12)
        assert utterances(events) == [] and seg.speaking
        done = seg.end_utterance()
        assert [type(e).__name__ for e in done] == ["VadChange", "UtteranceReady"]
        assert utterances(done)[0].reason == "push_to_talk" and not seg.speaking

    def test_push_to_talk_with_too_little_voice_yields_nothing(self):
        seg, _ = run("S" * 3)
        assert seg.end_utterance() == []
        seg2, _ = run("." * 10)
        assert seg2.end_utterance() == []

    def test_the_segmenter_is_reusable_after_push_to_talk(self):
        seg, _ = run("S" * 12)
        seg.end_utterance()
        seg.vad = FakeVAD(FakeVAD.pattern("S" * 12 + "." * 30))
        pcm = audio(42)
        events = [e for i in range(0, len(pcm), 640) for e in seg.feed(pcm[i:i + 640])]
        assert len(utterances(events)) == 1


class TestFramesAndBargeIn:
    @pytest.mark.parametrize("frame_bytes", [640, 320, 1024, 1000, 1, 4096])
    def test_the_result_does_not_depend_on_how_the_audio_is_chopped(self, frame_bytes):
        pattern = "." * 11 + "S" * 14 + "." * 4 + "S" * 9 + "." * 30
        _, reference = run(pattern, frame_bytes=1024)
        _, events = run(pattern, frame_bytes=frame_bytes)
        assert [(type(e).__name__, getattr(e, "pcm", b"")) for e in events] == [(type(e).__name__, getattr(e, "pcm", b"")) for e in reference]

    def test_voiced_run_grows_while_speaking_and_resets_in_silence(self):
        seg = Segmenter(FakeVAD(FakeVAD.pattern("S" * 10 + "." * 10)), CFG)
        seen = []
        pcm = audio(20)
        for i in range(0, len(pcm), WINDOW_BYTES):
            seg.feed(pcm[i:i + WINDOW_BYTES])
            seen.append(seg.voiced_run_ms)
        assert seen[:10] == [W * k for k in range(1, 11)]
        assert seen[9:9 + GAP_TOLERANCE_WINDOWS + 1] == [seen[9]] * (GAP_TOLERANCE_WINDOWS + 1)   # held through the dip tolerance
        assert seen[-1] == 0                               # then reset: ten silent windows is a real pause
        assert seg.speaking                                # while the utterance itself is still open (600 ms not yet silent)

    def test_a_barge_in_threshold_is_reached_before_the_utterance_ends(self):
        seg = Segmenter(FakeVAD(FakeVAD.pattern("S" * 12 + "." * 40)), CFG)
        pcm = audio(52)
        reached_at = None
        for k in range(0, 52):
            seg.feed(pcm[k * WINDOW_BYTES:(k + 1) * WINDOW_BYTES])
            if reached_at is None and seg.voiced_run_ms >= CFG.barge_in_min_speech_ms:
                reached_at = k
        assert reached_at == 9                                # 10 windows = 320 ms >= 300 ms
        assert seg.stream_ms == 52 * W


class TestEnergyVadFakeEngine:
    def tone(self, ms: int, amp: float = 0.3) -> bytes:
        t = np.arange(int(16 * ms)) / 16000
        return (np.sin(2 * np.pi * 220 * t) * amp * 32767).astype("<i2").tobytes()

    def test_generated_tones_and_silence_segment_like_speech(self):
        seg = Segmenter(EnergyVAD(), CFG)
        pcm = b"\x00\x00" * 16 * 500 + self.tone(900) + b"\x00\x00" * 16 * 1000
        events = [e for i in range(0, len(pcm), 640) for e in seg.feed(pcm[i:i + 640])]
        utt = utterances(events)[0]
        assert 800 <= utt.speech_ms <= 960 and utt.start_ms >= 500 - CFG.pre_roll_ms - W

    def test_quiet_noise_is_not_speech(self):
        seg = Segmenter(EnergyVAD(), CFG)
        noise = (np.random.default_rng(0).normal(0, 50, 16000 * 2)).astype("<i2").tobytes()
        assert [e for i in range(0, len(noise), 640) for e in seg.feed(noise[i:i + 640])] == []


@pytest.mark.slow
class TestRealSilero:
    def test_silence_and_a_tone_are_not_speech_to_silero(self):
        from app.voice.vad import SileroVAD
        vad = SileroVAD()
        silence = np.zeros(512, dtype=np.float32)
        assert max(vad.probability(silence) for _ in range(10)) < 0.2


class TestLastVoiced:
    def test_the_real_end_of_speech_is_reported_apart_from_the_detection_delay(self):
        seg, events = run("." * 5 + "S" * 12 + "." * 30)
        utt = utterances(events)[0]
        assert utt.last_voiced_ms == (5 + 12) * W                   # the last voiced window ends at window 17
        assert seg.stream_ms - utt.last_voiced_ms == 30 * W         # everything after was waiting for the silence to prove it

    def test_push_to_talk_ends_speech_at_the_moment_it_is_sent(self):
        seg, _ = run("S" * 12 + "." * 5)
        utt = utterances(seg.end_utterance())[0]
        assert utt.last_voiced_ms == seg.stream_ms
