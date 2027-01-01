"""GET /ws/voice: the voice pipeline's WebSocket. Protocol: docs/voice-protocol.md.

At the handshake:
- the Origin header must be one of CORS_ORIGINS or the socket is closed with 4403. A WebSocket
  handshake carries the browser's cookies but is covered by neither CORS nor our CSRF header, so
  without this check any web page could open a voice session as the signed-in visitor (cross-site
  WebSocket hijacking). Non-browser clients send no Origin and are allowed; a browser always sends one.
- identity comes from the same cookies as HTTP (`gx_access` with the live-session check, or `gx_guest`)
- one concurrent voice session per person (the slot is released when the socket ends, and expires on
  its own if the server dies), and the daily voice-seconds allowance is checked before anything runs.
"""
import json
import logging
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.auth.deps import get_identity
from app.auth.setup import cors_origins
from app.ratelimit.errors import RateLimitUnavailable
from app.voice.protocol import CLOSE_FORBIDDEN_ORIGIN, CLOSE_RATE_LIMITED, CLOSE_UNAVAILABLE
from app.voice.session import Disconnected, Frame, VoiceSession

router = APIRouter()
logger = logging.getLogger(__name__)


class WebSocketTransport:
    def __init__(self, ws: WebSocket):
        self.ws = ws

    async def send_json(self, data: dict) -> None:
        await self.ws.send_text(json.dumps(data, default=str))

    async def send_bytes(self, data: bytes) -> None:
        await self.ws.send_bytes(data)

    async def receive(self) -> Frame:
        message = await self.ws.receive()
        if message["type"] == "websocket.disconnect":
            raise Disconnected()
        if message.get("bytes") is not None:
            return Frame("bytes", message["bytes"])
        return Frame("text", message.get("text") or "")

    async def close(self, code: int, reason: str = "") -> None:
        await self.ws.close(code=code, reason=reason)


def origin_allowed(origin: str | None, settings) -> bool:
    if origin is None:
        return True                                   # not a browser (a browser always sends Origin on a WebSocket)
    allowed = {o.rstrip("/").lower() for o in cors_origins(settings)}
    return origin.rstrip("/").lower() in allowed


@router.websocket("/ws/voice")
async def voice_socket(websocket: WebSocket) -> None:
    state = websocket.app.state
    settings = state.settings
    # Accept first so the client receives the close *code* (a refusal before accept is an HTTP 403 that a
    # browser reports only as 1006). Nothing is read or processed before the Origin check.
    await websocket.accept()
    if not origin_allowed(websocket.headers.get("origin"), settings):
        logger.warning("Voice WebSocket refused: origin not allowed")
        await websocket.close(code=CLOSE_FORBIDDEN_ORIGIN, reason="origin not allowed")
        return

    services = getattr(state, "voice", None)
    transport = WebSocketTransport(websocket)
    if services is None:
        await _refuse(websocket, "voice_unavailable", "Voice is not enabled on this server.", CLOSE_UNAVAILABLE)
        return

    identity = await get_identity(websocket)
    if identity.kind == "guest" and identity.issue_guest_cookie:
        await _refuse(websocket, "guest_cookie_required", "Open the app first so a guest identity exists, or sign in.", 4401)
        return

    limiter = getattr(state, "limiter", None)
    session_id = uuid.uuid4().hex
    cfg = services.config.session
    slot_held = False
    if limiter is not None:
        try:
            granted = await limiter.acquire_voice_session(identity, session_id, cfg.max_sessions_per_user, cfg.max_session_s + 60)
        except RateLimitUnavailable:
            await _refuse(websocket, "unavailable", "Voice is temporarily unavailable.", CLOSE_UNAVAILABLE)
            return
        if not granted:
            await _refuse(websocket, "too_many_sessions", "You already have a voice session open.", CLOSE_RATE_LIMITED)
            return
        slot_held = True
    try:
        await VoiceSession(request=websocket, identity=identity, services=services, transport=transport).run()
    except WebSocketDisconnect:
        pass
    finally:
        if slot_held:
            await limiter.release_voice_session(identity, session_id)


async def _refuse(websocket: WebSocket, code: str, message: str, close_code: int) -> None:
    try:
        await websocket.send_text(json.dumps({"type": "error", "code": code, "message": message}))
        await websocket.close(code=close_code, reason=code)
    except Exception:
        pass
