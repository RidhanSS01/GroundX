"""Shared fixtures for auth tests: a FastAPI app wired like production, with fakes."""
from pathlib import Path

import fakeredis.aioredis
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.auth.email import RecordingEmailSender
from app.auth.setup import configure_security, init_auth_state
from app.core.config import Settings
from app.ratelimit.limiter import RateLimiter
from app.ratelimit.plans import load_plans

from .fake_mongo import FakeDB

PLANS_PATH = Path(__file__).resolve().parents[2] / "config" / "plans.yaml"
SECRET = "test-secret-" + "x" * 40
PASSWORD = "correct horse battery"


class Clock:
    def __init__(self, start: float = 1_800_000_000.0):
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def make_settings(**overrides) -> Settings:
    base = dict(
        JWT_SECRET=SECRET, ENV="dev", COOKIE_SECURE=False,
        GITHUB_CLIENT_ID="gh-client", GITHUB_CLIENT_SECRET="gh-secret",
        CORS_ORIGINS="http://localhost:3000", FRONTEND_URL="http://localhost:3000",
        API_PUBLIC_URL="http://localhost:8000", TRUSTED_PROXIES="",
    )
    base.update(overrides)
    return Settings(**base)


class World:
    """App + fakes + helpers."""

    def __init__(self, routers, **settings_overrides):
        self.settings = make_settings(**settings_overrides)
        self.db = FakeDB()
        self.redis = fakeredis.aioredis.FakeRedis()
        self.clock = Clock()
        self.emails = RecordingEmailSender()
        self.app = FastAPI()
        configure_security(self.app, self.settings)
        for r in routers:
            self.app.include_router(r)
        init_auth_state(
            self.app, settings=self.settings, db=self.db, redis=self.redis,
            clock=self.clock, email_sender=self.emails,
        )
        self.plans = load_plans(str(PLANS_PATH))
        self.limiter = RateLimiter(self.redis, self.plans, clock=self.clock)
        self.app.state.limiter = self.limiter

    def client(self, **kw) -> AsyncClient:
        return AsyncClient(
            transport=ASGITransport(app=self.app, client=kw.pop("peer", ("203.0.113.9", 5000))),
            base_url=f"{'https' if self.settings.COOKIE_SECURE else 'http'}://localhost:8000", **kw,
        )

    async def csrf(self, client: AsyncClient) -> str:
        resp = await client.get("/api/auth/csrf")
        return resp.json()["csrf_token"]

    async def post(self, client: AsyncClient, path: str, json=None, headers=None):
        token = client.cookies.get(self.settings.COOKIE_CSRF) or await self.csrf(client)
        h = {"X-CSRF-Token": token, **(headers or {})}
        return await client.post(path, json=json, headers=h)

    async def post_method(self, client: AsyncClient, method: str, path: str, json=None):
        token = client.cookies.get(self.settings.COOKIE_CSRF) or await self.csrf(client)
        return await client.request(method, path, json=json, headers={"X-CSRF-Token": token})

    async def signup(self, client, email="a@example.com", password=PASSWORD, name="Ada"):
        return await self.post(client, "/api/auth/signup", {"email": email, "password": password, "display_name": name})


    async def user_client(self, email="a@example.com", name="Ada", plan=None, role=None, **kw):
        """A signed-in client (cookies set) and the user's id."""
        client = self.client(**kw)
        await client.__aenter__()
        resp = await self.signup(client, email=email, name=name)
        assert resp.status_code == 201, resp.text
        user = next(u for u in self.db.users.docs if u["email"] == email)
        if plan:
            user["plan"] = plan
        if role:
            user["role"] = role
        return client, user["_id"]
