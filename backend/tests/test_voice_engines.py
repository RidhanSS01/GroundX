"""STT and TTS: request shapes (respx), fallback chains, circuit breakers, quota use, and the TTS cache."""
import asyncio
import threading
from types import SimpleNamespace

import httpx
import pytest
import respx

from app.adapters.errors import AuthError, ProviderServerError, ProviderTimeoutError, RateLimitedError
from app.adapters.openai_compatible import OpenAICompatibleAdapter, ProviderTimeouts
from app.services.gateway.circuit_breaker import CircuitBreaker
from app.voice.audio import pcm_to_wav, wav_to_pcm
from app.voice.fakes import FakeSTT, FakeTTS, decode_speech, encode_speech
from app.voice.stt import AllSTTEnginesFailed, GroqWhisperSTT, LocalWhisperSTT, STTChain
from app.voice.stt_base import STTAdapter, Transcript
from app.voice.tts import AllTTSEnginesFailed, KokoroTTS, TTSCache, TTSChain

pytestmark = pytest.mark.asyncio

URL = "https://api.groq.com/openai/v1/audio/transcriptions"
PCM = b"\x01\x00" * 16000          # one second at 16 kHz
CFG = {"model": "whisper-large-v3-turbo", "timeout_s": 8, "rpm": 20, "rpd": 2000, "audio_seconds_per_day": 28800}


def groq():
    return OpenAICompatibleAdapter("groq", "https://api.groq.com/openai/v1", "gsk-test-key", ProviderTimeouts())


class FakeQuota:
    def __init__(self, allow=True):
        self.allow = allow
        self.acquired = []
        self.blocked = []

    async def try_acquire(self, **kw):
        self.acquired.append(kw)
        return (True, "ok") if self.allow else (False, "quota_model_rpm_exhausted")

    async def mark_blocked(self, provider, until, model_key=None):
        self.blocked.append((provider, model_key, until))


def ok_json(text=" hello there "):
    return httpx.Response(200, json={"text": text})


class TestGroqWhisper:
    @respx.mock
    async def test_request_shape(self):
        route = respx.post(URL).mock(return_value=ok_json())
        stt = GroqWhisperSTT(groq(), CFG, prompt="Bellman-Ford, B-tree")
        result = await stt.transcribe(PCM, 16000)
        req = route.calls.last.request
        assert req.headers["authorization"] == "Bearer gsk-test-key"
        assert req.headers["content-type"].startswith("multipart/form-data")
        body = req.content
        for needle in (b'name="model"', b"whisper-large-v3-turbo", b'name="language"', b"\r\nen\r\n", b'name="temperature"',
                       b'name="response_format"', b"json", b'name="prompt"', b"Bellman-Ford, B-tree", b'filename="utterance.wav"', b"RIFF"):
            assert needle in body, needle
        assert (result.text, result.model) == ("hello there", "whisper-large-v3-turbo")
        assert result.audio_ms == pytest.approx(1000)

    @respx.mock
    async def test_the_uploaded_file_is_a_valid_wav_of_the_audio(self):
        route = respx.post(URL).mock(return_value=ok_json())
        await GroqWhisperSTT(groq(), CFG).transcribe(PCM, 16000)
        body = route.calls.last.request.content
        start = body.index(b"RIFF")
        pcm, rate = wav_to_pcm(body[start:body.index(b"\r\n--", start)])
        assert rate == 16000 and pcm == PCM

    @respx.mock
    async def test_no_prompt_field_when_none_is_configured(self):
        route = respx.post(URL).mock(return_value=ok_json())
        await GroqWhisperSTT(groq(), CFG).transcribe(PCM, 16000)
        assert b'name="prompt"' not in route.calls.last.request.content

    @respx.mock
    async def test_it_uses_the_providers_shared_client(self, monkeypatch):
        respx.post(URL).mock(return_value=ok_json())
        adapter = groq()
        created = []
        original = httpx.AsyncClient.__init__
        monkeypatch.setattr(httpx.AsyncClient, "__init__", lambda self, *a, **k: (created.append(1), original(self, *a, **k))[1])
        stt = GroqWhisperSTT(adapter, CFG)
        await stt.transcribe(PCM, 16000)
        await stt.transcribe(PCM, 16000)
        assert created == []

    @respx.mock
    async def test_limits_are_registered_in_the_quota_tracker(self):
        respx.post(URL).mock(return_value=ok_json())
        quota = FakeQuota()
        await GroqWhisperSTT(groq(), CFG, quota=quota).transcribe(PCM * 3, 16000)
        call = quota.acquired[0]
        assert call["provider"] == "groq" and call["model_key"] == "whisper-large-v3-turbo"
        assert call["model_limits"] == {"rpm": 20, "rpd": 2000, "tpd": 28800}
        assert call["estimated_tokens"] == 3                       # audio seconds

    @respx.mock
    async def test_an_exhausted_quota_means_no_request_is_sent(self):
        route = respx.post(URL).mock(return_value=ok_json())
        with pytest.raises(RateLimitedError):
            await GroqWhisperSTT(groq(), CFG, quota=FakeQuota(allow=False)).transcribe(PCM, 16000)
        assert route.call_count == 0

    @respx.mock
    @pytest.mark.parametrize("status,error", [(401, AuthError), (500, ProviderServerError), (503, ProviderServerError), (429, RateLimitedError)])
    async def test_http_errors_map_to_typed_errors(self, status, error):
        respx.post(URL).mock(return_value=httpx.Response(status, headers={"retry-after": "7"}, json={}))
        with pytest.raises(error):
            await GroqWhisperSTT(groq(), CFG).transcribe(PCM, 16000)

    @respx.mock
    async def test_a_429_blocks_that_model_for_the_stated_time(self):
        respx.post(URL).mock(return_value=httpx.Response(429, headers={"retry-after": "7"}, json={}))
        quota = FakeQuota()
        with pytest.raises(RateLimitedError) as err:
            await GroqWhisperSTT(groq(), CFG, quota=quota).transcribe(PCM, 16000)
        assert err.value.retry_after_s == 7.0
        assert quota.blocked[0][:2] == ("groq", "whisper-large-v3-turbo")

    @respx.mock
    async def test_timeouts_and_connection_failures_map_to_health_errors(self):
        from app.adapters.errors import ProviderConnectionError
        respx.post(URL).mock(side_effect=httpx.ReadTimeout("slow"))
        with pytest.raises(ProviderTimeoutError):
            await GroqWhisperSTT(groq(), CFG).transcribe(PCM, 16000)
        respx.post(URL).mock(side_effect=httpx.ConnectError("down"))
        with pytest.raises(ProviderConnectionError):
            await GroqWhisperSTT(groq(), CFG).transcribe(PCM, 16000)

    @respx.mock
    async def test_an_empty_transcript_is_returned_as_empty_text(self):
        respx.post(URL).mock(return_value=ok_json("   "))
        assert (await GroqWhisperSTT(groq(), CFG).transcribe(PCM, 16000)).text == ""


class StubModel:
    def __init__(self):
        self.calls = []

    def transcribe(self, audio, **kw):
        self.calls.append((threading.current_thread().name, kw, len(audio)))
        return iter([SimpleNamespace(text=" what is "), SimpleNamespace(text="binary search ")]), None


class TestLocalWhisper:
    async def test_inference_runs_off_the_event_loop_with_english_and_no_extra_vad(self):
        stt = LocalWhisperSTT({"model": "base.en", "compute_type": "int8", "beam_size": 1})
        stt._model = StubModel()
        result = await stt.transcribe(PCM, 16000)
        name, kw, n = stt._model.calls[0]
        assert name.startswith("stt") and name != threading.current_thread().name
        assert kw["language"] == "en" and kw["beam_size"] == 1 and kw["vad_filter"] is False
        assert n == 16000 and result.text == "what is binary search" and result.model == "faster-whisper:base.en"
        await stt.aclose()

    async def test_the_vocabulary_prompt_is_passed_when_set(self):
        stt = LocalWhisperSTT({"model": "base.en", "compute_type": "int8", "beam_size": 1})
        stt._model, stt.prompt = StubModel(), "Kafka, RabbitMQ"
        await stt.transcribe(PCM, 16000)
        assert stt._model.calls[0][1]["initial_prompt"] == "Kafka, RabbitMQ"

    async def test_a_model_failure_is_a_typed_health_error(self):
        stt = LocalWhisperSTT({"model": "base.en", "compute_type": "int8", "beam_size": 1})

        class Boom:
            def transcribe(self, *a, **k):
                raise RuntimeError("oom")

        stt._model = Boom()
        with pytest.raises(ProviderServerError):
            await stt.transcribe(PCM, 16000)


class ScriptedSTT(STTAdapter):
    def __init__(self, name, outcomes):
        self.name, self.outcomes, self.calls = name, list(outcomes), 0

    async def transcribe(self, pcm, sample_rate):
        self.calls += 1
        outcome = self.outcomes.pop(0) if self.outcomes else "text"
        if isinstance(outcome, Exception):
            raise outcome
        return Transcript(text=outcome, audio_ms=1, model=self.name, latency_ms=1)


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


class TestSTTChain:
    async def test_the_first_healthy_engine_wins(self):
        a, b = ScriptedSTT("a", ["from a"]), ScriptedSTT("b", ["from b"])
        assert (await STTChain([a, b]).transcribe(PCM, 16000)).text == "from a" and b.calls == 0

    async def test_a_failing_engine_falls_to_the_next_and_the_attempts_are_recorded(self):
        a, b = ScriptedSTT("a", [ProviderServerError(500, "x")]), ScriptedSTT("b", ["from b"])
        chain = STTChain([a, b])
        assert (await chain.transcribe(PCM, 16000)).text == "from b"
        assert chain.last_attempts == [{"engine": "a", "outcome": "ProviderServerError"}, {"engine": "b", "outcome": "success"}]

    async def test_a_rate_limit_falls_back_but_does_not_trip_the_breaker(self):
        a = ScriptedSTT("a", [RateLimitedError()] * 5)
        b = ScriptedSTT("b", ["b"] * 5)
        chain = STTChain([a, b])
        for _ in range(5):
            await chain.transcribe(PCM, 16000)
        assert a.calls == 5 and chain.state()["a"]["status"] == "closed"

    async def test_three_health_failures_open_the_circuit_then_it_recovers_through_a_trial(self):
        clock = Clock()
        a = ScriptedSTT("a", [ProviderTimeoutError()] * 3 + ["back"])
        b = ScriptedSTT("b", ["b"] * 10)
        chain = STTChain([a, b], CircuitBreaker(3, 30, 300, clock=clock))
        for _ in range(3):
            await chain.transcribe(PCM, 16000)
        assert chain.state()["a"]["status"] == "open"
        await chain.transcribe(PCM, 16000)
        assert a.calls == 3 and chain.last_attempts[0]["outcome"] == "circuit_open"       # skipped while open
        clock.t += 31
        assert (await chain.transcribe(PCM, 16000)).text == "back" and chain.state()["a"]["status"] == "closed"

    async def test_all_engines_failing_raises_with_every_attempt(self):
        chain = STTChain([ScriptedSTT("a", [ProviderServerError(500, "x")]), ScriptedSTT("b", [AuthError()])])
        with pytest.raises(AllSTTEnginesFailed) as err:
            await chain.transcribe(PCM, 16000)
        assert [a["engine"] for a in err.value.attempts] == ["a", "b"]

    async def test_an_empty_transcript_is_a_success_not_a_failure(self):
        chain = STTChain([ScriptedSTT("a", [""]), ScriptedSTT("b", ["no"])])
        assert (await chain.transcribe(PCM, 16000)).text == ""


class TestFakeSpeechRoundTrip:
    async def test_text_survives_fake_tts_to_fake_stt(self):
        for text in ["what is binary search", "how does bellman ford handle negative edges", "it's O(n log n)!"]:
            assert decode_speech(encode_speech(text)) == text
            assert (await FakeSTT().transcribe(encode_speech(text), 16000)).text == text

    async def test_audio_without_text_transcribes_to_nothing(self):
        assert (await FakeSTT().transcribe(PCM, 16000)).text == ""

    async def test_the_encoded_audio_is_loud_enough_for_the_energy_vad_and_the_text_is_inside_the_speech(self):
        import numpy as np
        pcm = encode_speech("what is a heap")
        assert np.abs(np.frombuffer(pcm, dtype="<i2")).max() > 5000 and len(pcm) >= 16000 * 0.3 * 2


class StubKokoro:
    def __init__(self, rate=24000):
        self.rate, self.calls = rate, []

    def create(self, text, voice, speed, lang):
        import numpy as np
        self.calls.append((threading.current_thread().name, text, voice, speed, lang))
        return np.full(2400, 0.25, dtype=np.float32), self.rate


KOKORO_CFG = {"model_path": "data/models/x.onnx", "voices_path": "data/models/v.bin", "voice": "af_heart", "lang": "en-us", "sample_rate": 24000, "speed": 1.0}


class TestKokoro:
    async def test_synthesis_runs_off_the_loop_and_returns_s16le_pcm(self, tmp_path):
        tts = KokoroTTS(KOKORO_CFG, tmp_path)
        tts._engine = StubKokoro()
        pcm = await tts.synthesize("Hello there.")
        name, text, voice, speed, lang = tts._engine.calls[0]
        assert name.startswith("tts") and (text, voice, speed, lang) == ("Hello there.", "af_heart", 1.0, "en-us")
        assert len(pcm) == 4800 and int.from_bytes(pcm[:2], "little", signed=True) == 8191
        await tts.aclose()

    async def test_a_sample_rate_surprise_and_missing_model_files_are_typed_errors(self, tmp_path):
        tts = KokoroTTS(KOKORO_CFG, tmp_path)
        tts._engine = StubKokoro(rate=22050)
        with pytest.raises(ProviderServerError):
            await tts.synthesize("x")
        missing = KokoroTTS(KOKORO_CFG, tmp_path)
        with pytest.raises(ProviderServerError, match="could not start"):
            await missing.synthesize("x")


class TestTTSCache:
    async def test_miss_then_hit(self, tmp_path):
        cache = TTSCache(tmp_path, 1)
        assert await cache.get("Hello.", "k|v|1.0|24000") is None
        await cache.put("Hello.", "k|v|1.0|24000", b"\x01\x02" * 100)
        assert await cache.get("Hello.", "k|v|1.0|24000") == b"\x01\x02" * 100
        assert (cache.hits, cache.misses) == (1, 1)

    async def test_the_key_depends_on_text_engine_voice_speed_and_rate(self):
        base = TTSCache.key("Hi.", "kokoro|af_heart|1.0|24000")
        assert len({base, TTSCache.key("Hi!", "kokoro|af_heart|1.0|24000"), TTSCache.key("Hi.", "kokoro|am_adam|1.0|24000"),
                    TTSCache.key("Hi.", "kokoro|af_heart|1.2|24000"), TTSCache.key("Hi.", "other|af_heart|1.0|24000"),
                    TTSCache.key("Hi.", "kokoro|af_heart|1.0|16000")}) == 6
        assert TTSCache.key("Hi.", "kokoro|af_heart|1.0|24000") == base and len(base) == 64

    async def test_least_recently_used_entries_are_evicted_at_the_size_limit(self, tmp_path):
        cache = TTSCache(tmp_path, 1, max_bytes=1000)
        for name in "abc":
            await cache.put(name, "i", name.encode() * 400)
        assert await cache.get("a", "i") is None and await cache.get("b", "i") is not None     # a was oldest
        assert cache.evictions == 1 and cache.total_bytes <= 1000

    async def test_reading_an_entry_protects_it_from_eviction(self, tmp_path):
        cache = TTSCache(tmp_path, 1, max_bytes=1000)
        await cache.put("a", "i", b"a" * 400)
        await cache.put("b", "i", b"b" * 400)
        await cache.get("a", "i")                                    # a is now the most recently used
        await cache.put("c", "i", b"c" * 400)
        assert await cache.get("b", "i") is None and await cache.get("a", "i") is not None

    async def test_the_cache_survives_a_restart_and_keeps_its_size_accounting(self, tmp_path):
        await TTSCache(tmp_path, 1).put("Hello.", "i", b"x" * 500)
        again = TTSCache(tmp_path, 1)
        assert again.total_bytes == 500 and await again.get("Hello.", "i") == b"x" * 500

    async def test_oversized_and_empty_audio_is_not_stored(self, tmp_path):
        cache = TTSCache(tmp_path, 1, max_bytes=100)
        await cache.put("big", "i", b"x" * 101)
        await cache.put("empty", "i", b"")
        assert cache.total_bytes == 0 and list(tmp_path.glob("*.pcm")) == []

    async def test_a_file_deleted_behind_its_back_is_a_miss_not_an_error(self, tmp_path):
        cache = TTSCache(tmp_path, 1)
        await cache.put("x", "i", b"1234")
        for f in tmp_path.glob("*.pcm"):
            f.unlink()
        assert await cache.get("x", "i") is None and cache.total_bytes == 0

    async def test_concurrent_puts_keep_the_index_consistent(self, tmp_path):
        cache = TTSCache(tmp_path, 1, max_bytes=5000)
        await asyncio.gather(*[cache.put(f"t{i}", "i", bytes([i]) * 300) for i in range(30)])
        assert cache.total_bytes <= 5000
        assert cache.total_bytes == sum(f.stat().st_size for f in tmp_path.glob("*.pcm"))

    async def test_no_temporary_files_are_left_behind(self, tmp_path):
        cache = TTSCache(tmp_path, 1)
        await asyncio.gather(*[cache.put(f"t{i}", "i", b"z" * 50) for i in range(10)])
        assert [p for p in tmp_path.iterdir() if p.suffix != ".pcm"] == []


class TestTTSChain:
    async def test_a_cache_hit_never_calls_the_engine(self, tmp_path):
        engine = FakeTTS()
        chain = TTSChain([engine], TTSCache(tmp_path, 1))
        first = await chain.synthesize("Binary search halves the range.")
        second = await chain.synthesize("Binary search halves the range.")
        assert (first[2], second[2]) == (False, True) and first[0] == second[0] and engine.spoken == ["Binary search halves the range."]

    async def test_a_failing_engine_falls_to_the_next(self, tmp_path):
        bad, good = FakeTTS(fail_on="x"), FakeTTS()
        bad.name, good.name = "bad", "good"
        chain = TTSChain([bad, good], TTSCache(tmp_path, 1))
        pcm, rate, hit = await chain.synthesize("an x here")
        assert pcm and rate == 24000 and good.spoken == ["an x here"]

    async def test_the_circuit_opens_after_three_failures_and_all_failing_raises(self, tmp_path):
        bad = FakeTTS(fail_on="x")
        chain = TTSChain([bad], None, CircuitBreaker(3, 30, 300, clock=Clock()))
        for _ in range(3):
            with pytest.raises(AllTTSEnginesFailed):
                await chain.synthesize("x")
        with pytest.raises(AllTTSEnginesFailed) as err:
            await chain.synthesize("x")
        assert err.value.attempts[0]["outcome"] == "circuit_open"

    async def test_the_wav_helper_round_trips_pcm(self):
        pcm = b"\x10\x00\xf0\xff" * 100
        assert wav_to_pcm(pcm_to_wav(pcm, 24000)) == (pcm, 24000)
