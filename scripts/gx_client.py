"""Signed-in HTTP clients for scripts that call the running server's admin endpoints.

Admin endpoints require an admin session. Put an admin's credentials in the environment or in .env:
    GROUNDX_ADMIN_EMAIL=...   GROUNDX_ADMIN_PASSWORD=...
(Promote that account first with scripts/create_admin.py.) Credentials are never printed.
"""
import os

import httpx
from dotenv import dotenv_values

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class MissingAdminCredentials(RuntimeError):
    pass


def _credentials() -> tuple[str, str]:
    file_values = dotenv_values(os.path.join(ROOT, ".env"))
    email = os.environ.get("GROUNDX_ADMIN_EMAIL") or file_values.get("GROUNDX_ADMIN_EMAIL")
    password = os.environ.get("GROUNDX_ADMIN_PASSWORD") or file_values.get("GROUNDX_ADMIN_PASSWORD")
    if not email or not password:
        raise MissingAdminCredentials(
            "Set GROUNDX_ADMIN_EMAIL and GROUNDX_ADMIN_PASSWORD (env or .env) for an admin account."
        )
    return email, password


def admin_client(base_url: str, timeout: float = 90) -> httpx.Client:
    email, password = _credentials()
    client = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)
    token = client.get("/api/auth/csrf").json()["csrf_token"]
    resp = client.post("/api/auth/login", json={"email": email, "password": password}, headers={"X-CSRF-Token": token})
    resp.raise_for_status()
    client.headers["X-CSRF-Token"] = client.cookies.get("gx_csrf") or token  # rotated on login
    return client


async def async_admin_client(base_url: str, timeout: float = 30) -> httpx.AsyncClient:
    email, password = _credentials()
    client = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout)
    token = (await client.get("/api/auth/csrf")).json()["csrf_token"]
    resp = await client.post("/api/auth/login", json={"email": email, "password": password}, headers={"X-CSRF-Token": token})
    resp.raise_for_status()
    client.headers["X-CSRF-Token"] = client.cookies.get("gx_csrf") or token
    return client
