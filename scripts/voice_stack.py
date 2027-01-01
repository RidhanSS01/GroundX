#!/usr/bin/env python3
"""A throwaway voice backend for measurements: `from voice_stack import VoiceStack`.

It starts the real API (real LLM providers, real STT/TTS models) on its own port with:
  - a throwaway MongoDB database (gx_e2e_voice_<id>) and Redis database /6, both removed afterwards
  - an admin account seeded in that database (unlimited, so a benchmark is not rate limited)
  - the project's real Qdrant collections, which it only READS (no ingestion, no writes)
  - a voice config variant (STT chain order, TTS cache folder) so one run can compare engines

Nothing of the running dev server, its database or its cache is touched. MongoDB, Redis and Qdrant
must be running locally.
"""
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import httpx
import yaml

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY = os.path.join(ROOT, "env", "bin", "python")
PASSWORD_ENV = ("GROUNDX_ADMIN_EMAIL", "GROUNDX_ADMIN_PASSWORD")


class VoiceStack:
    def __init__(self, stt_chain: list[str] | None = None, port: int = 8102, tts_cache_dir: str | None = None,
                 stt_prompt: str | None = None, extra_env: dict | None = None, mode: str = "real"):
        self.port = port
        self.url = f"http://localhost:{port}"
        self.tmp = tempfile.mkdtemp(prefix="gx-voice-")
        self.db = f"gx_e2e_voice_{secrets.token_hex(3)}"
        self.cache_dir = tts_cache_dir or os.path.join(self.tmp, "tts_cache")
        cfg = yaml.safe_load(open(os.path.join(ROOT, "config", "voice.yaml")))
        if stt_chain:
            cfg["stt"]["chain"] = stt_chain
        if stt_prompt is not None:
            cfg["stt"]["prompt"] = stt_prompt
        cfg["tts"]["cache"]["dir"] = self.cache_dir
        self.cfg_path = os.path.join(self.tmp, "voice.yaml")
        yaml.safe_dump(cfg, open(self.cfg_path, "w"))
        self.env = {
            **os.environ, "ENV": "dev", "MONGODB_DB_NAME": self.db, "REDIS_URL": "redis://localhost:6379/6",
            "JWT_SECRET": secrets.token_urlsafe(48), "CORS_ORIGINS": "http://localhost:3000", "VOICE_CONFIG_PATH": self.cfg_path,
            "VOICE_MODE": mode, "API_PUBLIC_URL": self.url, "FRONTEND_URL": "http://localhost:3000", **(extra_env or {}),
        }
        self.proc: subprocess.Popen | None = None
        self.admin = None

    def start(self, timeout: float = 240.0) -> "VoiceStack":
        seed = subprocess.run([PY, "scripts/e2e_support.py", "seed", "--students", "1"], cwd=ROOT, env=self.env, capture_output=True, text=True)
        if seed.returncode:
            raise RuntimeError(f"seeding failed: {seed.stderr[-400:]}")
        creds = json.loads(seed.stdout.strip().splitlines()[-1])
        self.admin = {"GROUNDX_ADMIN_EMAIL": creds["admin"]["email"], "GROUNDX_ADMIN_PASSWORD": creds["password"]}
        self.log = open(os.path.join(self.tmp, "server.log"), "w")
        self.proc = subprocess.Popen(
            [os.path.join(ROOT, "env", "bin", "uvicorn"), "app.main:app", "--app-dir", "backend", "--port", str(self.port), "--log-level", "info"],
            cwd=ROOT, env=self.env, stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True,
        )
        t0 = time.time()
        while True:
            try:
                if httpx.get(f"{self.url}/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if self.proc.poll() is not None:
                raise RuntimeError("the server exited:\n" + open(self.log.name).read()[-1500:])
            if time.time() - t0 > timeout:
                raise RuntimeError("the server did not start in time")
            time.sleep(0.5)
        return self

    def wait_voice_ready(self, timeout: float = 240.0) -> dict:
        """Models load in the background: wait until the voice status says ready (needs admin sign-in)."""
        os.environ.update(self.admin)
        sys.path.insert(0, os.path.dirname(__file__))
        from gx_client import admin_client
        client = admin_client(self.url)
        t0 = time.time()
        while time.time() - t0 < timeout:
            status = client.get("/api/admin/voice").json()
            if status.get("ready") or status.get("load_error"):
                return status
            time.sleep(1)
        raise RuntimeError("voice models did not load in time")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is not None:
            # The server died before we stopped it: keep its log, it is the only evidence of why.
            keep = os.path.join(tempfile.gettempdir(), f"gx-voice-crash-{self.db}.log")
            try:
                shutil.copy(self.log.name, keep)
                print(f"!! the voice server exited by itself with code {self.proc.returncode}; its log is kept at {keep}", flush=True)
            except Exception:
                pass
        if self.proc and self.proc.poll() is None:
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
                self.proc.wait(timeout=15)
            except Exception:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
        subprocess.run([PY, "scripts/e2e_support.py", "cleanup"], cwd=ROOT, env=self.env, capture_output=True, text=True)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def __enter__(self):
        try:
            return self.start()
        except BaseException:
            self.stop()                    # a stack that failed to start must not keep the port or its database
            raise

    def __exit__(self, *exc):
        self.stop()


if __name__ == "__main__":
    with VoiceStack() as stack:
        print(f"Voice stack on {stack.url} (database {stack.db}). Admin credentials:")
        print(f"  export GROUNDX_ADMIN_EMAIL={stack.admin['GROUNDX_ADMIN_EMAIL']}")
        print("  export GROUNDX_ADMIN_PASSWORD=<printed to the environment of child processes only>")
        print("Press Ctrl+C to stop and clean up.")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
