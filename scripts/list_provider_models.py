#!/usr/bin/env python3
"""List available models from each enabled provider.

Usage:
    python scripts/list_provider_models.py
"""
import asyncio
import os
import sys

import httpx
import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings


async def main():
    settings = get_settings()
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    providers_path = os.path.join(project_root, settings.PROVIDERS_CONFIG_PATH)

    with open(providers_path) as f:
        data = yaml.safe_load(f)

    providers = data.get("providers", {})

    for name, cfg in providers.items():
        api_key_env = cfg.get("api_key_env")
        api_key = ""
        if api_key_env:
            api_key = os.environ.get(api_key_env, "") or getattr(settings, api_key_env, "")

        if api_key_env and not api_key:
            print(f"\n{'=' * 50}")
            print(f"  {name}: SKIPPED (no {api_key_env})")
            continue

        base_url = cfg.get("base_url", "").rstrip("/")
        if "${OLLAMA_BASE_URL}" in base_url:
            base_url = base_url.replace("${OLLAMA_BASE_URL}", settings.OLLAMA_BASE_URL)

        print(f"\n{'=' * 50}")
        print(f"  {name} — {base_url}")
        print(f"{'=' * 50}")

        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(f"{base_url}/models", headers=headers)
                resp.raise_for_status()
                models = resp.json().get("data", [])

            for m in sorted(models, key=lambda x: x.get("id", "")):
                model_id = m.get("id", "unknown")
                owned = m.get("owned_by", "")
                print(f"  {model_id:55s} {owned}")

            print(f"  ({len(models)} models)")

        except Exception as e:
            print(f"  ERROR: {e}")


if __name__ == "__main__":
    asyncio.run(main())
