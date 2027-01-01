"""The voice session end to end with fake VAD/STT/TTS and the real chat turn: protocol, pipeline, limits."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from app.auth.deps import Identity
from app.voice.fakes import FakeSTT, FakeTTS, encode_speech
from app.voice.session import Disconnected, Frame, State

from .test_query_log import _intent_result, _refused_result, drain, harness  # noqa: F401
from .voice_helpers import (
    FRAME, MemoryTransport, make_services, settle, silence, speech, start_session, tone_only, voice_config,
)

pytestmark = pytest.mark.asyncio

GUEST = Identity(kind="guest", plan="guest", guest_id="g" * 32)
USER = Identity(kind="user", plan="free", user={"_id": "u1", "plan": "free"})


def ws(app):
    return SimpleNamespace(app=app, client=SimpleNamespace(host="203.0.113.9"), headers={})


class Rig:
    def __init__(self, harness, identity=GUEST, services=None, transport=None, **kw):
        self.app, self.db, self.state, self.world = harness
        self.identity = identity
        self.services = services or make_services()
        self.transport = transport or MemoryTransport()
        self.session, self.task = start_session(ws(self.app), identity, self.services, self.transport, **kw)

    async def start(self, **extra):
        self.transport.send_text(type="start", sample_rate=16000, format="pcm_s16le", **extra)
        await settle(lambda: self.transport.events("ready") or self.transport.closed)

    async def say(self, text: str, tail_ms: int = 900):
        self.transport.send_audio(speech(text, tail_ms))

    async def until_done(self, count: int = 1, timeout: float = 5.0):
        await settle(lambda: len(self.transport.events("done")) >= count or self.transport.closed, timeout)

    async def stop(self):
        self.transport.hang_up()
        await asyncio.wait_for(self.task, 5)


@pytest.fixture
def rig(harness):
    made = []

    def factory(**kw):
        r = Rig(harness, **kw)
        made.append(r)
        return r

    yield factory
    for r in made:
        if not r.task.done():
            r.task.cancel()


class TestHandshake:
    async def test_start_gets_ready_with_the_formats_and_limits(self, rig):
        r = rig()
        await r.start()
        ready = r.transport.events("ready")[0]
        assert ready["v"] == 1 and ready["input"] == {"sample_rate": 16000, "format": "pcm_s16le", "frame_ms": 20, "max_frame_bytes": 32768}
        assert ready["output"] == {"sample_rate": 24000, "format": "pcm_s16le", "chunk_ms": 100}
        assert ready["limits"] == {"idle_timeout_s": 60, "max_session_s": 900} and ready["conversation_id"] is None
        await r.stop()

    @pytest.mark.parametrize("msg,code", [
        ({"sample_rate": 44100, "format": "pcm_s16le"}, "unsupported_format"),
        ({"sample_rate": 16000, "format": "pcm_f32le"}, "unsupported_format"),
        ({"sample_rate": 16000, "format": "pcm_s16le", "channels": 2}, "unsupported_format"),
        ({"sample_rate": 16000, "format": "pcm_s16le", "domains": "dsa"}, "bad_domains"),
        ({"sample_rate": 16000, "format": "pcm_s16le", "conversation_id": ""}, "bad_conversation_id"),
        ({"sample_rate": 16000, "format": "pcm_s16le", "conversation_id": "nope"}, "conversation_not_found"),
    ])
    async def test_a_bad_start_is_an_error_event_and_a_4400_close(self, rig, msg, code):
        r = rig()
        r.transport.send_text(type="start", **msg)
        await settle(lambda: r.transport.closed)
        assert r.transport.events("error")[0]["code"] == code and r.transport.closed[0] == 4400
        await asyncio.wait_for(r.task, 2)

    async def test_audio_or_text_before_start_is_refused(self, rig):
        r = rig()
        r.transport.send_audio(silence(40))
        await settle(lambda: r.transport.closed)
        assert r.transport.events("error")[0]["code"] == "not_started" and r.transport.closed[0] == 4400
        r2 = rig()
        r2.transport.send_text(type="stop")
        await settle(lambda: r2.transport.closed)
        assert r2.transport.events("error")[0]["code"] == "not_started"

    async def test_non_json_control_is_refused(self, rig):
        r = rig()
        r.transport.inbox.put_nowait(Frame("text", "not json"))
        await settle(lambda: r.transport.closed)
        assert r.transport.events("error")[0]["code"] == "bad_json"

    async def test_no_start_within_ten_seconds_closes(self, rig, monkeypatch):
        import app.voice.session as module
        monkeypatch.setattr(module, "START_TIMEOUT_S", 0.05)
        r = rig()
        await settle(lambda: r.transport.closed)
        assert r.transport.events("error")[0]["code"] == "start_timeout"

    async def test_models_that_are_not_ready_close_with_unavailable(self, rig):
        services = make_services()
        services.ready.clear()
        services.load_error = "FileNotFoundError: kokoro"
        services.ready.set()
        r = rig(services=services)
        await settle(lambda: r.transport.closed)
        assert r.transport.events("error")[0]["code"] == "voice_unavailable" and r.transport.closed[0] == 4503

    async def test_a_second_start_and_unknown_messages_do_not_end_the_session(self, rig):
        r = rig()
        await r.start()
        r.transport.send_text(type="start", sample_rate=16000, format="pcm_s16le")
        r.transport.send_text(type="dance")
        await settle(lambda: len(r.transport.events("error")) >= 2)
        assert [e["code"] for e in r.transport.events("error")] == ["already_started", "unknown_message"]
        assert not r.transport.closed
        await r.stop()


class TestOneQuestion:
    async def test_the_full_event_sequence_for_one_spoken_question(self, rig):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        seq = r.transport.sequence()
        assert seq[0] == "ready" and seq[1:3] == ["vad", "vad"] and seq[3] == "transcript"
        order = [t for t in seq if t != "audio"]
        assert order.index("transcript") < order.index("meta") < order.index("sources") < order.index("answer_delta")      # sources are known before the first token
        assert order.index("sentence") < order.index("audio_start") < order.index("audio_end") < order.index("metrics") < order.index("done")
        assert seq.count("audio") > 0 and seq[-1] == "done" and seq[-2] == "metrics"
        v1, v2 = r.transport.events("vad")
        assert v1["speaking"] is True and v2["speaking"] is False
        t = r.transport.events("transcript")[0]
        assert t["text"] == "what is binary search" and t["final"] is True and t["stt_model"] == "fake" and t["audio_ms"] > 200
        await r.stop()

    async def test_the_screen_gets_the_full_markdown_and_the_speaker_only_the_clean_sentences(self, rig):
        r = rig()
        r.state["result"] = _intent_result()                               # a canned answer: "O(log n)."
        await r.start()
        await r.say("time complexity of binary search")
        await r.until_done()
        assert "".join(e["text"] for e in r.transport.events("answer_delta")) == "O(log n)."
        assert [e["text"] for e in r.transport.events("sentence")] == ["O of log n."]
        await r.stop()

    async def test_streamed_markdown_from_the_model_is_spoken_without_symbols_or_citations(self, rig):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        screen = "".join(e["text"] for e in r.transport.events("answer_delta"))
        assert screen == "Binary search halves the range. [1]"
        assert [e["text"] for e in r.transport.events("sentence")] == ["Binary search halves the range."]
        await r.stop()

    async def test_sentences_audio_start_and_audio_end_pair_up_with_sizes_matching(self, rig):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        starts, ends = r.transport.events("audio_start"), r.transport.events("audio_end")
        assert [s["index"] for s in starts] == [e["index"] for e in ends] == list(range(len(starts)))
        assert all(s["sample_rate"] == 24000 and s["format"] == "pcm_s16le" for s in starts)
        assert r.transport.audio_bytes() > 0 and r.transport.audio_bytes() % 2 == 0
        await r.stop()

    async def test_sources_and_meta_follow_the_chat_shape(self, rig):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        meta, sources = r.transport.events("meta")[0], r.transport.events("sources")[0]
        assert meta["conversation_id"] and meta["message_id"] == meta["query_id"] and meta["rewritten_query"] is None
        assert [s["source_file"] for s in sources["sources"]][0] == "dsa/algorithms/binary-search.md"
        assert sources["retrieval"]["layer"] == "full_search" and sources["partial"] is False and sources["cached"] is False
        done = r.transport.events("done")[0]
        assert done["query_id"] == meta["query_id"] and done["partial"] is False
        await r.stop()

    async def test_a_second_question_continues_the_same_conversation_and_ids_differ(self, rig):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await r.until_done(1)
        await r.say("and its space complexity")
        await r.until_done(2)
        metas = r.transport.events("meta")
        assert metas[0]["conversation_id"] == metas[1]["conversation_id"] and metas[0]["query_id"] != metas[1]["query_id"]
        assert len(r.db.conversations.docs) == 1
        assert [m["role"] for m in r.db.messages.docs] == ["user", "assistant", "user", "assistant"]
        await r.stop()

    async def test_start_can_resume_an_existing_conversation(self, rig):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        cid = r.transport.events("meta")[0]["conversation_id"]
        await r.stop()
        r2 = rig()
        await r2.start(conversation_id=cid)
        assert r2.transport.events("ready")[0]["conversation_id"] == cid
        await r2.say("how about a heap")
        await r2.until_done()
        assert r2.transport.events("meta")[0]["conversation_id"] == cid
        await r2.stop()

    async def test_someone_elses_conversation_is_not_found(self, rig):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        cid = r.transport.events("meta")[0]["conversation_id"]
        await r.stop()
        other = rig(identity=Identity(kind="guest", plan="guest", guest_id="h" * 32))
        other.transport.send_text(type="start", sample_rate=16000, format="pcm_s16le", conversation_id=cid)
        await settle(lambda: other.transport.closed)
        assert other.transport.events("error")[0]["code"] == "conversation_not_found"

    async def test_a_refusal_is_spoken_as_one_short_sentence(self, rig):
        r = rig()
        r.state["result"] = _refused_result()
        await r.start()
        await r.say("what is the weather today")
        await r.until_done()
        assert [e["text"] for e in r.transport.events("sentence")] == ["I don't have enough information to answer this question."]
        assert r.transport.events("sources")[0]["sources"] == []
        await r.stop()

    async def test_the_query_is_logged_with_the_voice_channel_and_metrics(self, rig):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        await drain()
        await settle(lambda: r.db.query_log.docs and "voice" in r.db.query_log.docs[0])
        row = r.db.query_log.docs[0]
        assert row["channel"] == "voice" and row["voice"]["stt_model"] == "fake" and row["voice"]["ttfa_ms"] >= 0
        assert row["voice"]["layer"] == "full_search" and row["guest_id"] == "g" * 32
        await r.stop()


class TestSilenceAndNoise:
    async def test_audio_with_no_words_gives_an_empty_transcript_and_no_model_call(self, rig):
        r = rig()
        await r.start()
        r.transport.send_audio(tone_only(500) + silence(900))
        await settle(lambda: r.transport.events("transcript"))
        await asyncio.sleep(0.05)
        assert r.transport.events("transcript")[0]["text"] == ""
        assert r.transport.events("meta") == [] and r.state["pipeline_queries"] == [] and r.db.messages.docs == []
        await r.stop()

    async def test_pure_silence_does_nothing(self, rig):
        r = rig()
        await r.start()
        r.transport.send_audio(silence(3000))
        await asyncio.sleep(0.1)
        assert r.transport.sequence() == ["ready"]
        await r.stop()

    async def test_a_click_is_not_an_utterance(self, rig):
        r = rig()
        await r.start()
        r.transport.send_audio(silence(300) + tone_only(100) + silence(1500))
        await asyncio.sleep(0.1)
        assert r.transport.sequence() == ["ready"]
        await r.stop()

    async def test_push_to_talk_ends_the_utterance_without_waiting_for_silence(self, rig):
        r = rig()
        await r.start()
        r.transport.send_audio(encode_speech("what is binary search"))        # no trailing silence at all
        r.transport.send_text(type="end_utterance")
        await r.until_done()
        assert r.transport.events("transcript")[0]["text"] == "what is binary search"
        await r.stop()


# ----------------------------------------------------------------------------------------------------
# A model we can hold back, and a clock we can move
# ----------------------------------------------------------------------------------------------------
from app.api import chat as chat_module  # noqa: E402
from app.ratelimit.errors import RateLimited  # noqa: E402
from app.services.classifier import Classification  # noqa: E402

SENTENCES = [f"Sentence number {i} says something useful about the topic." for i in range(1, 13)]


@pytest.fixture
def model(harness, monkeypatch):
    """gateway_stream replaced by one that waits for `gate` before the first token and records what was read."""
    ctl = SimpleNamespace(gate=asyncio.Event(), tokens=[s + " " for s in SENTENCES], yielded=0, closed=False, started=asyncio.Event())
    ctl.gate.set()

    async def fake_stream(**kwargs):
        trace = kwargs["trace"]
        trace.update(attempts=[], skipped=[], was_fallback=False)

        async def gen():
            ctl.started.set()
            try:
                await ctl.gate.wait()
                for token in ctl.tokens:
                    ctl.yielded += 1
                    yield token
                    await asyncio.sleep(0)
                trace["attempts"].append({"model": "groq-small", "provider": "groq", "outcome": "success", "ttft_ms": 50,
                                          "latency_ms": 90, "input_tokens": 0, "output_tokens": 9, "tokens_estimated": True})
            finally:
                ctl.closed = True

        return gen(), Classification("simple_factual", "rule", "high"), "groq-small", "groq"

    monkeypatch.setattr(chat_module, "gateway_stream", fake_stream)
    return ctl


BARGE = encode_speech("how about a heap")


def assistant_messages(db):
    return [m for m in db.messages.docs if m["role"] == "assistant"]


class FakeClock:
    """Time that moves only when someone sleeps: pacing can be checked exactly and instantly."""

    def __init__(self):
        self.t = 100.0

    def now(self):
        return self.t

    async def sleep(self, dt):
        self.t += dt
        await asyncio.sleep(0)


class TestBargeIn:
    async def test_speech_while_thinking_cancels_the_model_stores_a_partial_and_answers_the_new_question(self, rig, model):
        r = rig()
        model.gate.clear()                                          # the model has not produced a token yet
        await r.start()
        await r.say("what is binary search")
        await settle(lambda: r.session.state == State.THINKING and model.started.is_set())
        r.transport.send_audio(BARGE)
        await settle(lambda: r.transport.events("interrupted"))
        assert r.transport.events("interrupted")[0]["reason"] == "speech"
        assert model.closed is True                                # the provider stream was closed
        await drain()
        first = assistant_messages(r.db)
        assert len(first) == 1 and first[0]["partial"] is True and first[0]["content"] == ""
        assert r.state["stored"] == []                              # nothing was cached
        assert r.db.query_log.docs[0]["partial"] is True

        model.gate.set()
        r.transport.send_audio(silence(900))                        # the barge-in utterance ends
        await r.until_done()
        assert [t["text"] for t in r.transport.events("transcript")] == ["what is binary search", "how about a heap"]
        assert len(r.transport.events("done")) == 1 and r.transport.events("meta")[1]["query_id"] != r.transport.events("meta")[0]["query_id"]
        assert r.session.state == State.LISTENING
        await r.stop()

    async def test_speech_while_speaking_stops_the_audio_within_one_frame_and_keeps_the_partial_text(self, rig, model):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await settle(lambda: len(r.transport.events("audio_start")) >= 1 and r.transport.audio_bytes() > 0)
        assert r.session.state == State.SPEAKING
        r.transport.send_audio(BARGE)
        await settle(lambda: r.transport.events("interrupted"))
        seq = r.transport.sequence()
        cut = seq.index("interrupted")
        frames_before = seq[:cut].count("audio")
        await asyncio.sleep(0.15)
        after = r.transport.sequence()[cut + 1:]
        assert "audio" not in after[:after.index("audio_start")] if "audio_start" in after else "audio" not in after
        assert r.transport.sequence().count("audio") >= frames_before and model.closed is True
        assert model.yielded < len(model.tokens)                    # generation stopped early: only a few sentences ahead of speech
        await drain()
        first = assistant_messages(r.db)[0]
        assert first["partial"] is True and first["content"].startswith("Sentence number 1") and first["content"] != "".join(model.tokens)
        assert r.state["stored"] == []

        r.transport.send_audio(silence(900))
        await r.until_done()
        assert r.transport.events("transcript")[-1]["text"] == "how about a heap" and len(r.transport.events("done")) == 1
        await r.stop()

    async def test_interrupting_an_answer_the_model_already_finished_still_flags_it_partial(self, rig, model):
        model.tokens = ["Short answer here. ", "Second short one. "]          # fits entirely in the queues: the model ends first
        r = rig()
        r.transport.bytes_gate = asyncio.Event()                   # the client is slow to read audio, so speech outlasts the model
        await r.start()
        await r.say("what is binary search")
        await settle(lambda: model.yielded == len(model.tokens) and r.transport.events("audio_start"))
        await asyncio.sleep(0.05)
        assert assistant_messages(r.db)[0]["partial"] is False      # saved complete: the model is done
        r.transport.send_audio(BARGE)
        await settle(lambda: r.transport.events("interrupted"))
        await drain()
        first = assistant_messages(r.db)[0]
        assert first["partial"] is True and first["content"] == "".join(model.tokens)   # whole text stored, flagged as not fully heard
        assert len(assistant_messages(r.db)) == 1
        r.transport.bytes_gate.set()
        r.transport.send_audio(silence(900))
        await r.until_done()
        await r.stop()

    async def test_the_interrupted_answers_queued_audio_is_dropped(self, rig, model):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await settle(lambda: len(r.transport.events("audio_start")) >= 1)
        started_before = len(r.transport.events("audio_start"))
        r.transport.send_audio(BARGE)
        await settle(lambda: r.transport.events("interrupted"))
        await asyncio.sleep(0.2)
        # nothing of the old answer starts after the interruption (the new question's answer has not begun yet)
        after_cut = r.transport.sequence()[r.transport.sequence().index("interrupted"):]
        assert "audio_start" not in after_cut and "sentence" not in after_cut
        assert len(r.transport.events("audio_start")) == started_before
        await r.stop()

    async def test_a_short_noise_while_speaking_is_not_a_barge_in(self, rig, model):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await settle(lambda: r.transport.audio_bytes() > 0)
        r.transport.send_audio(tone_only(240) + silence(900))      # an utterance (8+ windows of 32 ms) but under the 300 ms interruption threshold
        await asyncio.sleep(0.2)
        assert r.transport.events("interrupted") == []
        await r.until_done()
        assert len(r.transport.events("transcript")) == 1 and model.yielded == len(model.tokens)
        await r.stop()

    async def test_the_interrupt_message_stops_everything_and_returns_to_listening(self, rig, model):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await settle(lambda: r.transport.audio_bytes() > 0)
        r.transport.send_text(type="interrupt")
        await settle(lambda: r.transport.events("interrupted"))
        assert r.transport.events("interrupted")[0]["reason"] == "client"
        await settle(lambda: r.session.state == State.LISTENING)
        assert model.closed and r.transport.events("done") == []
        await r.stop()

    async def test_interrupt_with_nothing_in_flight_is_ignored(self, rig):
        r = rig()
        await r.start()
        r.transport.send_text(type="interrupt")
        await asyncio.sleep(0.05)
        assert r.transport.events("interrupted") == []
        await r.stop()

    async def test_after_a_barge_in_the_next_answer_is_normal_and_complete(self, rig, model):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await settle(lambda: r.transport.audio_bytes() > 0)
        r.transport.send_audio(BARGE + silence(900))
        await r.until_done()
        await drain()
        done = r.transport.events("done")[0]
        assert done["partial"] is False
        screen = "".join(e["text"] for e in r.transport.events("answer_delta")[-len(SENTENCES):])
        assert [m["partial"] for m in assistant_messages(r.db)] == [True, False]
        assert assistant_messages(r.db)[1]["content"] == "".join(model.tokens)
        assert len(r.state["stored"]) == 1                           # only the complete answer was cached
        await r.stop()

    async def test_an_interruption_before_the_first_token_is_charged_like_a_refusal(self, rig, model):
        r = rig()
        model.gate.clear()
        await r.start()
        before = (await r.world.limiter.usage(GUEST))["daily"]["used"]
        await r.say("what is binary search")
        await settle(lambda: model.started.is_set() and r.session.state == State.THINKING)
        r.transport.send_text(type="interrupt")
        await settle(lambda: r.transport.events("interrupted"))
        await drain()
        used = (await r.world.limiter.usage(GUEST))["daily"]["used"] - before
        assert used == 1 + 2                                         # admission/refusal cost 1 + HyDE's 2, not the full 5
        await r.stop()

    async def test_hanging_up_mid_answer_releases_the_slot_and_stores_a_partial(self, rig, model):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await settle(lambda: r.transport.audio_bytes() > 0)
        await r.stop()
        await drain()
        assert (await r.world.limiter.usage(GUEST))["active_streams"] == 0
        assert assistant_messages(r.db)[0]["partial"] is True and r.state["stored"] == []


class TestPipeline:
    async def test_audio_is_paced_to_stay_just_ahead_of_playback(self, rig, model):
        clock = FakeClock()
        r = rig(now=clock.now, sleep=clock.sleep)
        stamps = []
        orig = r.transport.send_bytes

        async def stamped(data):
            stamps.append(clock.now())
            await orig(data)

        r.transport.send_bytes = stamped
        model.tokens = ["Sentence one is five words. "]            # 5 words -> 600 ms of fake audio -> 6 frames of 100 ms
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        offsets = [round(t - stamps[0], 3) for t in stamps]
        # frame k may be sent once everything more than the 400 ms lead has been "played"
        assert offsets == [0.0, 0.0, 0.0, 0.0, 0.0, 0.1][:len(offsets)] or offsets == [0.0, 0.0, 0.0, 0.0, 0.1, 0.2]
        await r.stop()

    async def test_the_model_and_the_synthesiser_cannot_run_far_ahead_of_a_slow_client(self, rig, model):
        tts = FakeTTS(ms_per_word=20)
        r = rig(services=make_services(tts=tts))
        r.transport.bytes_gate = asyncio.Event()                   # the client reads no audio
        await r.start()
        await r.say("what is binary search")
        await settle(lambda: len(tts.spoken) >= 1)
        await asyncio.sleep(0.3)
        assert len(tts.spoken) <= r.services.config.answer.queue_size + 2
        assert model.yielded < len(model.tokens)                   # the provider stream is not being read to the end
        r.transport.bytes_gate.set()
        await r.until_done()
        assert model.yielded == len(model.tokens)
        await r.stop()

    async def test_first_chunk_rule_lets_speech_start_before_the_first_sentence_ends(self, rig, model):
        model.tokens = ["First, we sort the whole list properly, and then we search it step by step until done. "]
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        assert [e["text"] for e in r.transport.events("sentence")] == ["First, we sort the whole list properly,", "and then we search it step by step until done."]
        await r.stop()

    async def test_long_canned_answers_are_cut_for_speech_but_not_for_the_screen(self, rig):
        from app.services.intent_matcher import IntentResult
        from app.services.retrieval_pipeline import RetrievalPipelineResult
        long_answer = " ".join(f"Sentence {i} has exactly six words." for i in range(1, 60))
        r = rig()
        r.state["result"] = RetrievalPipelineResult(layer="intent", answer=long_answer, retrieval_time_ms=0,
                                                    intent_result=IntentResult(answer=long_answer, topic="t", matched_pattern="p", confidence=1.0))
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        sentences = [e["text"] for e in r.transport.events("sentence")]
        assert sentences[-1] == "The rest is on screen." and len(sentences) < 59
        assert sum(len(s.split()) for s in sentences[:-1]) <= round(r.services.config.answer.max_spoken_words * 1.25)
        assert "".join(e["text"] for e in r.transport.events("answer_delta")) == long_answer
        await r.stop()

    async def test_a_tts_failure_mid_answer_keeps_the_text_flowing(self, rig, model):
        r = rig(services=make_services(tts=FakeTTS(fail_on="number 3", ms_per_word=20)))
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        assert [e["code"] for e in r.transport.events("error")] == ["tts_unavailable"]
        assert len(r.transport.events("sentence")) == 2              # sentences 1 and 2 were spoken
        assert "".join(e["text"] for e in r.transport.events("answer_delta")) == "".join(model.tokens)
        assert r.transport.events("done")
        await r.stop()


class TestMetrics:
    async def test_the_metrics_event_has_the_breakdown_and_it_adds_up(self, rig, model):
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        m = r.transport.events("metrics")[0]
        for key in ("endpoint_ms", "stt_ms", "stt_model", "rewrite_ms", "retrieval_ms", "llm_first_token_ms", "first_sentence_ready_ms",
                    "tts_first_chunk_ms", "tts_cache_hit", "ttfa_ms", "ttfa_after_endpoint_ms", "total_ms", "layer", "unaccounted_ms", "speech_end"):
            assert key in m, key
        assert 570 <= m["endpoint_ms"] <= 700                          # 600 ms of silence had to prove the speech was over
        assert m["stt_model"] == "fake" and m["layer"] == "full_search" and m["tts_cache_hit"] is False
        assert m["ttfa_ms"] >= m["endpoint_ms"] + m["stt_ms"] and m["ttfa_ms"] == m["ttfa_after_endpoint_ms"] + m["endpoint_ms"] - 0 or abs(m["ttfa_ms"] - m["ttfa_after_endpoint_ms"] - m["endpoint_ms"]) <= 40
        assert m["total_ms"] >= m["ttfa_ms"] and m["unaccounted_ms"] < 200
        await r.stop()

    async def test_a_cached_sentence_is_reported_as_a_tts_cache_hit(self, rig, model, tmp_path):
        from app.voice.tts import TTSCache
        cache = TTSCache(tmp_path, 1)
        r = rig(services=make_services(cache=cache))
        await r.start()
        await r.say("what is binary search")
        await r.until_done(1)
        r.state["result"] = r.state["result"]
        await r.say("what is binary search again please")
        await r.until_done(2)
        first, second = r.transport.events("metrics")
        assert first["tts_cache_hit"] is False and second["tts_cache_hit"] is True
        await r.stop()


class TestLimitsAndFailures:
    async def test_a_session_that_starts_with_no_allowance_left_is_refused_at_once(self, rig, harness):
        *_, world = harness
        await world.limiter.add_voice_seconds(GUEST, 61)
        r = rig()
        r.transport.send_text(type="start", sample_rate=16000, format="pcm_s16le")
        await settle(lambda: r.transport.closed)
        assert r.transport.closed[0] == 4429
        assert json.loads(r.transport.closed[1])["retry_after_s"] > 0
        assert r.transport.events("error")[0]["code"] == "voice_limit"
        await asyncio.wait_for(r.task, 2)

    async def test_the_seconds_of_each_utterance_are_added_to_the_allowance(self, rig, harness):
        *_, world = harness
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        used = await world.limiter.voice_seconds_used(GUEST)
        assert 0.4 < used < 3
        await r.stop()

    async def test_admins_have_no_voice_limit(self, rig, harness):
        *_, world = harness
        admin = Identity(kind="user", plan="admin", user={"_id": "ad", "plan": "admin", "role": "admin"})
        await world.limiter.add_voice_seconds(admin, 10_000)
        r = rig(identity=admin)
        await r.start()
        assert r.transport.events("ready") and not r.transport.closed
        await r.stop()

    async def test_a_burst_limit_is_an_error_event_and_the_session_carries_on(self, rig, harness, monkeypatch):
        *_, world = harness
        real = world.limiter.admit
        calls = []

        async def flaky(identity, request_id, guest_ip=None):
            calls.append(1)
            if len(calls) == 1:
                raise RateLimited("burst", 4.2, limit=10, remaining=0)
            return await real(identity, request_id, guest_ip=guest_ip)

        monkeypatch.setattr(world.limiter, "admit", flaky)
        r = rig()
        await r.start()
        await r.say("what is binary search")
        await settle(lambda: r.transport.events("error"))
        err = r.transport.events("error")[0]
        assert (err["code"], err["scope"], err["retry_after_s"]) == ("rate_limited", "burst", 4.2) and not r.transport.closed
        await r.say("what is binary search")
        await r.until_done()
        assert r.transport.events("done") and r.transport.events("meta")
        await r.stop()

    async def test_stt_failing_is_an_error_event_without_charging_or_a_model_call(self, rig):
        from app.adapters.errors import ProviderServerError
        from app.voice.stt import STTChain
        from app.voice.stt_base import STTAdapter

        class Broken(STTAdapter):
            name = "broken"

            async def transcribe(self, pcm, sample_rate):
                raise ProviderServerError(500, "down")

        services = make_services()
        services.stt = STTChain([Broken()])
        r = rig(services=services)
        await r.start()
        await r.say("what is binary search")
        await settle(lambda: r.transport.events("error"))
        assert r.transport.events("error")[0]["code"] == "stt_unavailable"
        assert r.state["pipeline_queries"] == [] and r.session.state == State.LISTENING
        await r.stop()

    async def test_the_stt_fallback_engine_is_named_in_the_transcript(self, rig):
        from app.adapters.errors import ProviderTimeoutError
        from app.voice.stt import STTChain
        from app.voice.stt_base import STTAdapter

        class Slow(STTAdapter):
            name = "groq-whisper"

            async def transcribe(self, pcm, sample_rate):
                raise ProviderTimeoutError()

        local = FakeSTT()
        local.name = "local-whisper"
        services = make_services()
        services.stt = STTChain([Slow(), local])
        r = rig(services=services)
        await r.start()
        await r.say("what is binary search")
        await r.until_done()
        assert r.transport.events("transcript")[0]["text"] == "what is binary search"
        await r.stop()

    async def test_an_oversized_frame_closes_with_1009(self, rig):
        r = rig()
        await r.start()
        r.transport.inbox.put_nowait(Frame("bytes", b"\x00" * 40000))
        await settle(lambda: r.transport.closed)
        assert r.transport.closed[0] == 1009

    async def test_an_odd_length_frame_is_ignored_with_one_warning(self, rig):
        r = rig()
        await r.start()
        r.transport.inbox.put_nowait(Frame("bytes", b"\x00" * 641))
        r.transport.inbox.put_nowait(Frame("bytes", b"\x00" * 641))
        await settle(lambda: r.transport.events("error"))
        await asyncio.sleep(0.05)
        assert [e["code"] for e in r.transport.events("error")] == ["bad_audio"] and not r.transport.closed
        await r.stop()

    async def test_stop_closes_normally(self, rig):
        r = rig()
        await r.start()
        r.transport.send_text(type="stop")
        await settle(lambda: r.transport.closed)
        assert r.transport.closed[0] == 1000

    async def test_an_idle_session_is_closed(self, rig):
        from dataclasses import replace
        cfg = voice_config()
        cfg = replace(cfg, session=replace(cfg.session, idle_timeout_s=0.1))
        r = rig(services=make_services(cfg))
        await r.start()
        await settle(lambda: r.transport.closed)
        assert r.transport.closed == (1000, "idle timeout") and r.transport.events("error")[-1]["code"] == "idle_timeout"

    async def test_the_session_length_is_capped(self, rig):
        clock = FakeClock()
        r = rig(now=clock.now)
        await r.start()
        clock.t += 901
        r.transport.send_audio(silence(40))
        await settle(lambda: r.transport.closed)
        assert r.transport.closed[1] == "session time limit" and r.transport.events("error")[-1]["code"] == "session_time_limit"


class TestVoiceAllowanceDuringASession:
    async def test_the_utterance_that_finds_the_allowance_used_up_closes_the_session_with_4429(self, rig, harness):
        *_, world = harness
        r = rig()
        await r.start()
        await world.limiter.add_voice_seconds(GUEST, 60)           # the allowance runs out while the session is open
        await r.say("what is binary search")
        await settle(lambda: r.transport.closed)
        assert r.transport.closed[0] == 4429 and json.loads(r.transport.closed[1])["retry_after_s"] > 0
        assert r.transport.events("transcript") == [] and r.state["pipeline_queries"] == []
