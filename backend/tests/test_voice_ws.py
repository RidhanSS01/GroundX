"""/ws/voice: Origin check, cookie identity, session slots, and a real WebSocket round trip."""
import asyncio
import json
import socket
from types import SimpleNamespace

import pytest
import pytest_asyncio
import uvicorn
import websockets

from app.api import voice_ws
from app.api.auth import router as auth_router
from app.api.voice_ws import origin_allowed, voice_socket
from app.core.config import Settings
from app.voice.fakes import encode_speech

from .auth_helpers import World
from .test_query_log import _l3_result, drain, harness  # noqa: F401
from .voice_helpers import make_services, settle, silence, speech, voice_config

pytestmark = pytest.mark.asyncio

ALLOWED = "http://localhost:3000"


class FakeWebSocket:
    """Just enough of Starlette's WebSocket to run the endpoint in the test's own event loop."""

    def __init__(self, app, headers=None, cookies=None):
        self.app = app
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        self.cookies = cookies or {}
        self.scope = {"type": "websocket"}
        self.client = SimpleNamespace(host="203.0.113.9")
        self.sent: list[tuple[str, object]] = []
        self.accepted = False
        self.closed: tuple[int, str] | None = None
        self.inbox: asyncio.Queue = asyncio.Queue()

    async def accept(self):
        self.accepted = True

    async def close(self, code=1000, reason=""):
        self.closed = (code, reason)

    async def send_text(self, text):
        self.sent.append(("text", json.loads(text)))

    async def send_bytes(self, data):
        self.sent.append(("bytes", len(data)))

    async def receive(self):
        return await self.inbox.get()

    # client side
    def say(self, **msg):
        self.inbox.put_nowait({"type": "websocket.receive", "text": json.dumps(msg)})

    def audio(self, pcm):
        for i in range(0, len(pcm), 640):
            self.inbox.put_nowait({"type": "websocket.receive", "bytes": pcm[i:i + 640]})

    def hang_up(self):
        self.inbox.put_nowait({"type": "websocket.disconnect", "code": 1000})

    def types(self):
        return [d["type"] for t, d in self.sent if t == "text"]

    def event(self, kind):
        return next((d for t, d in self.sent if t == "text" and d["type"] == kind), None)


@pytest.fixture
def app(harness):
    app, db, state, world = harness
    app.state.voice = make_services()
    app.include_router(voice_ws.router)               # the live-socket tests reach the endpoint through the real routing
    return app


def connect(app, origin=ALLOWED, cookies=None, **headers):
    h = dict(headers)
    if origin is not None:
        h["origin"] = origin
    return FakeWebSocket(app, h, cookies if cookies is not None else {"gx_guest": "a" * 32})


async def run(ws):
    task = asyncio.create_task(voice_socket(ws))
    return task


class TestOriginCheck:
    @pytest.mark.parametrize("origin", ["https://evil.example", "http://localhost:3001", "null", "http://localhost", "https://localhost:3000", "http://localhost:3000.evil.com"])
    async def test_a_disallowed_origin_is_closed_with_4403_before_anything_is_read(self, app, origin):
        ws = connect(app, origin)
        ws.say(type="start", sample_rate=16000, format="pcm_s16le")
        await asyncio.wait_for(voice_socket(ws), 2)
        assert ws.accepted and ws.closed == (4403, "origin not allowed")
        assert ws.sent == []                                          # not even an error event: it is a cross-site page
        assert ws.inbox.qsize() == 1                                  # the start message was never read

    @pytest.mark.parametrize("origin", [ALLOWED, ALLOWED + "/", "HTTP://LOCALHOST:3000", None])
    async def test_allowed_origins_and_non_browser_clients_proceed(self, app, origin):
        ws = connect(app, origin)
        ws.say(type="start", sample_rate=16000, format="pcm_s16le")
        task = await run(ws)
        await settle(lambda: ws.event("ready"))
        assert ws.closed is None
        ws.hang_up()
        await asyncio.wait_for(task, 2)

    async def test_a_refused_origin_takes_no_session_slot(self, app, harness):
        *_, world = harness
        await asyncio.wait_for(voice_socket(connect(app, "https://evil.example")), 2)
        assert [k async for k in world.redis.scan_iter("rl:voice:sessions:*")] == []

    async def test_the_allowed_list_comes_from_cors_origins(self):
        s = Settings(CORS_ORIGINS="https://app.example.com, http://localhost:3000")
        assert origin_allowed("https://app.example.com", s) and origin_allowed("http://localhost:3000", s)
        assert not origin_allowed("https://app.example.com.evil.io", s) and not origin_allowed("", s)


class TestIdentity:
    async def test_a_signed_in_user_is_identified_from_the_access_cookie(self, app, harness):
        _, db, state, world = harness
        client, uid = await world.user_client("v@example.com", "V")
        cookies = {k: v for k, v in client.cookies.items()}
        ws = connect(app, cookies=cookies)
        ws.say(type="start", sample_rate=16000, format="pcm_s16le")
        task = await run(ws)
        await settle(lambda: ws.event("ready"))
        ws.audio(speech("what is binary search"))
        await settle(lambda: ws.event("done"))
        await drain()
        assert db.query_log.docs[0]["user_id"] == uid and db.conversations.docs[0]["user_id"] == uid
        ws.hang_up()
        await asyncio.wait_for(task, 2)
        await client.aclose()

    async def test_a_guest_with_a_cookie_is_identified_as_that_guest(self, app, harness):
        _, db, state, world = harness
        ws = connect(app, cookies={"gx_guest": "b" * 32})
        ws.say(type="start", sample_rate=16000, format="pcm_s16le")
        task = await run(ws)
        await settle(lambda: ws.event("ready"))
        ws.audio(speech("what is binary search"))
        await settle(lambda: ws.event("done"))
        await drain()
        assert db.query_log.docs[0]["guest_id"] == "b" * 32 and db.query_log.docs[0]["user_id"] is None
        ws.hang_up()
        await asyncio.wait_for(task, 2)

    async def test_no_cookie_at_all_is_refused_so_a_fresh_identity_cannot_dodge_the_limits(self, app):
        ws = connect(app, cookies={})
        await asyncio.wait_for(voice_socket(ws), 2)
        assert ws.event("error")["code"] == "guest_cookie_required" and ws.closed[0] == 4401

    async def test_a_signed_out_access_cookie_no_longer_counts(self, app, harness):
        _, db, state, world = harness
        client, uid = await world.user_client("w@example.com", "W")
        cookies = {k: v for k, v in client.cookies.items()}
        await world.post(client, "/api/auth/logout")                     # revokes the session; the cookie still looks valid for minutes
        ws = connect(app, cookies={"gx_access": cookies["gx_access"]})
        await asyncio.wait_for(voice_socket(ws), 2)
        assert ws.event("error")["code"] == "guest_cookie_required"
        await client.aclose()

    async def test_a_disabled_user_is_refused(self, app, harness):
        _, db, state, world = harness
        client, uid = await world.user_client("x@example.com", "X")
        cookies = {k: v for k, v in client.cookies.items()}
        await world.db.users.update_one({"_id": uid}, {"$set": {"status": "disabled"}})
        ws = connect(app, cookies={"gx_access": cookies["gx_access"]})
        await asyncio.wait_for(voice_socket(ws), 2)
        assert ws.event("error")["code"] == "guest_cookie_required"
        await client.aclose()


class TestSessionSlot:
    async def test_a_second_session_for_the_same_person_is_refused_until_the_first_ends(self, app):
        first = connect(app)
        first.say(type="start", sample_rate=16000, format="pcm_s16le")
        t1 = await run(first)
        await settle(lambda: first.event("ready"))
        second = connect(app)
        await asyncio.wait_for(voice_socket(second), 2)
        assert second.event("error")["code"] == "too_many_sessions" and second.closed[0] == 4429
        first.hang_up()
        await asyncio.wait_for(t1, 2)
        third = connect(app)
        third.say(type="start", sample_rate=16000, format="pcm_s16le")
        t3 = await run(third)
        await settle(lambda: third.event("ready"))
        third.hang_up()
        await asyncio.wait_for(t3, 2)

    async def test_the_slot_is_released_when_the_session_crashes(self, app, monkeypatch):
        async def boom(self):
            raise RuntimeError("session blew up")

        monkeypatch.setattr(voice_ws.VoiceSession, "run", boom)
        with pytest.raises(RuntimeError):
            await asyncio.wait_for(voice_socket(connect(app)), 2)
        monkeypatch.undo()
        ws = connect(app)
        ws.say(type="start", sample_rate=16000, format="pcm_s16le")
        task = await run(ws)
        await settle(lambda: ws.event("ready"))                      # the slot was free again
        ws.hang_up()
        await asyncio.wait_for(task, 2)

    async def test_two_people_can_each_have_a_session(self, app):
        a, b = connect(app, cookies={"gx_guest": "a" * 32}), connect(app, cookies={"gx_guest": "b" * 32})
        for ws in (a, b):
            ws.say(type="start", sample_rate=16000, format="pcm_s16le")
        ta, tb = await run(a), await run(b)
        await settle(lambda: a.event("ready") and b.event("ready"))
        for ws in (a, b):
            ws.hang_up()
        await asyncio.wait_for(asyncio.gather(ta, tb), 2)

    async def test_voice_not_enabled_is_a_clear_refusal(self, harness):
        app, *_ = harness
        app.state.voice = None
        ws = connect(app)
        await asyncio.wait_for(voice_socket(ws), 2)
        assert ws.event("error")["code"] == "voice_unavailable" and ws.closed[0] == 4503

    async def test_the_concurrent_session_limit_is_configurable(self, app):
        from dataclasses import replace
        cfg = voice_config()
        app.state.voice = make_services(replace(cfg, session=replace(cfg.session, max_sessions_per_user=2)))
        sockets = [connect(app) for _ in range(3)]
        tasks = []
        for ws in sockets[:2]:
            ws.say(type="start", sample_rate=16000, format="pcm_s16le")
            tasks.append(await run(ws))
        await settle(lambda: all(w.event("ready") for w in sockets[:2]))
        await asyncio.wait_for(voice_socket(sockets[2]), 2)
        assert sockets[2].event("error")["code"] == "too_many_sessions"
        for ws in sockets[:2]:
            ws.hang_up()
        await asyncio.wait_for(asyncio.gather(*tasks), 2)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest_asyncio.fixture
async def live_server(app):
    """The real ASGI app served by uvicorn in this event loop: genuine WebSocket frames and close codes."""
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="off", ws="websockets-sansio"))
    task = asyncio.create_task(server.serve())
    for _ in range(200):
        if server.started:
            break
        await asyncio.sleep(0.02)
    yield f"ws://127.0.0.1:{port}/ws/voice"
    server.should_exit = True
    await asyncio.wait_for(task, 5)


class TestRealWebSocket:
    async def test_a_forbidden_origin_gets_the_4403_close_code_on_the_wire(self, live_server):
        async with websockets.connect(live_server, origin="https://evil.example", additional_headers={"Cookie": "gx_guest=" + "a" * 32}) as ws:
            with pytest.raises(websockets.ConnectionClosed) as err:
                await asyncio.wait_for(ws.recv(), 3)
        assert err.value.rcvd.code == 4403

    async def test_a_spoken_question_round_trip_over_a_real_socket(self, live_server):
        async with websockets.connect(live_server, origin=ALLOWED, additional_headers={"Cookie": "gx_guest=" + "c" * 32}) as ws:
            await ws.send(json.dumps({"type": "start", "sample_rate": 16000, "format": "pcm_s16le"}))
            ready = json.loads(await asyncio.wait_for(ws.recv(), 3))
            assert ready["type"] == "ready" and ready["v"] == 1
            pcm = speech("what is binary search")
            for i in range(0, len(pcm), 640):
                await ws.send(pcm[i:i + 640])
            kinds, audio_frames = [], 0
            while "done" not in kinds:
                message = await asyncio.wait_for(ws.recv(), 5)
                if isinstance(message, bytes):
                    audio_frames += 1
                else:
                    kinds.append(json.loads(message)["type"])
            assert kinds[:3] == ["vad", "vad", "transcript"] and "answer_delta" in kinds and "metrics" in kinds
            assert audio_frames > 0

    async def test_an_oversized_binary_frame_closes_with_1009(self, live_server):
        async with websockets.connect(live_server, origin=ALLOWED, additional_headers={"Cookie": "gx_guest=" + "d" * 32}) as ws:
            await ws.send(json.dumps({"type": "start", "sample_rate": 16000, "format": "pcm_s16le"}))
            await asyncio.wait_for(ws.recv(), 3)
            await ws.send(b"\x00" * 40000)
            with pytest.raises(websockets.ConnectionClosed) as err:
                while True:
                    await asyncio.wait_for(ws.recv(), 3)
        assert err.value.rcvd.code == 1009
