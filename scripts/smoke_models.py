#!/usr/bin/env python3
"""Smoke test every enabled model — one non-streaming + one streaming call each.

Reports: success/failure, HTTP error message, whether reasoning was observed,
visible answer, answer TTFT, total tokens, reasoning tokens.

Respects quota tracker. Exit non-zero if any enabled model fails.

Usage:
    cd backend && PYTHONPATH=. python ../scripts/smoke_models.py
"""
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings
from app.adapters import init_adapters, get_adapter
from app.services.registry import ModelRegistry


async def smoke_one(model_cfg, adapter):
    """Run one complete + one stream call. Returns a result dict."""
    model_id = model_cfg.model_id
    messages = [{"role": "user", "content": "Reply with the word OK."}]
    reasoning = model_cfg.reasoning or {}
    system_prompt_mode = model_cfg.system_prompt_mode

    result = {
        "model": model_cfg.name,
        "provider": model_cfg.provider,
        "model_id": model_id,
    }

    # Non-streaming
    try:
        t0 = time.perf_counter()
        resp = await adapter.complete(
            messages, model_id, max_tokens=64,
            reasoning=reasoning, system_prompt_mode=system_prompt_mode,
        )
        latency = round((time.perf_counter() - t0) * 1000)
        result["complete_ok"] = True
        result["complete_text"] = resp.text[:100]
        result["complete_latency_ms"] = latency
        result["input_tokens"] = resp.input_tokens
        result["output_tokens"] = resp.output_tokens
        result["reasoning_tokens"] = resp.reasoning_tokens
        result["tokens_estimated"] = resp.tokens_estimated
    except Exception as exc:
        result["complete_ok"] = False
        result["complete_error"] = f"{type(exc).__name__}: {exc}"

    # Streaming
    try:
        t0 = time.perf_counter()
        tokens = []
        ttft = None
        async for tok in adapter.stream(
            messages, model_id, max_tokens=64,
            reasoning=reasoning, system_prompt_mode=system_prompt_mode,
        ):
            if ttft is None:
                ttft = round((time.perf_counter() - t0) * 1000)
            tokens.append(tok)
        stream_latency = round((time.perf_counter() - t0) * 1000)
        result["stream_ok"] = True
        result["stream_text"] = "".join(tokens)[:100]
        result["stream_ttft_ms"] = ttft
        result["stream_latency_ms"] = stream_latency
    except Exception as exc:
        result["stream_ok"] = False
        result["stream_error"] = f"{type(exc).__name__}: {exc}"

    return result


async def smoke_route_override(model_cfg, adapter, effort_override):
    """Send one complete call with a resolved effort override. Returns a result dict."""
    model_id = model_cfg.model_id
    messages = [{"role": "user", "content": "Reply with the word OK."}]
    reasoning = dict(model_cfg.reasoning or {})
    if effort_override == "minimum":
        allowed = model_cfg.allowed_efforts
        if allowed:
            reasoning["effort"] = allowed[0]
    else:
        reasoning["effort"] = effort_override

    result = {
        "model": model_cfg.name,
        "provider": model_cfg.provider,
        "resolved_effort": reasoning.get("effort"),
    }

    try:
        resp = await adapter.complete(
            messages, model_id, max_tokens=32,
            reasoning=reasoning, system_prompt_mode=model_cfg.system_prompt_mode,
        )
        result["ok"] = True
        result["text"] = resp.text[:60]
    except Exception as exc:
        result["ok"] = False
        result["error"] = f"{type(exc).__name__}: {exc}"

    return result


async def run_route_overrides(registry, provider_registry):
    """For each route with reasoning_effort_override, test each reasoning model."""
    results = []
    for route_name, route in registry.routes.items():
        if not route.reasoning_effort_override:
            continue
        for cname in route.candidates:
            model = registry.models.get(cname)
            if not model or not model.reasoning:
                continue
            if not provider_registry.is_enabled(model.provider):
                results.append({
                    "route": route_name, "model": model.name,
                    "provider": model.provider, "skipped": True,
                    "reason": "provider disabled",
                })
                continue
            adapter = get_adapter(model.provider)
            r = await smoke_route_override(
                model, adapter, route.reasoning_effort_override,
            )
            r["route"] = route_name
            results.append(r)
    return results


async def main():
    import argparse
    parser = argparse.ArgumentParser(description="Smoke test models")
    parser.add_argument("--routes", action="store_true",
                        help="Test route reasoning_effort_overrides instead of all models")
    args = parser.parse_args()

    settings = get_settings()
    project_root = os.path.join(os.path.dirname(__file__), "..")
    provider_registry = init_adapters(settings=settings)

    models_path = os.path.join(project_root, settings.MODELS_CONFIG_PATH)
    routing_path = os.path.join(project_root, settings.ROUTING_CONFIG_PATH)
    registry = ModelRegistry(models_path, routing_path)

    if args.routes:
        results = await run_route_overrides(registry, provider_registry)
        print()
        print(f"{'Route':<18} {'Model':<22} {'Effort':<10} {'Result':<8} {'Answer'}")
        print("-" * 90)

        any_fail = False
        for r in results:
            if r.get("skipped"):
                print(f"{r['route']:<18} {r['model']:<22} {'—':<10} {'SKIP':<8} "
                      f"{r.get('reason', '')}")
                continue
            ok = "OK" if r.get("ok") else "FAIL"
            effort = r.get("resolved_effort", "—")
            answer = r.get("text", r.get("error", ""))[:40]
            if not r.get("ok"):
                any_fail = True
            print(f"{r['route']:<18} {r['model']:<22} {effort:<10} {ok:<8} {answer}")
            if not r.get("ok"):
                print(f"  └─ {r.get('error', '')}")

        print()
        total = len([r for r in results if not r.get("skipped")])
        passed = len([r for r in results if r.get("ok")])
        print(f"Route overrides: {passed}/{total} passed")
        if any_fail:
            sys.exit(1)
        return

    results = []
    for name, model in registry.models.items():
        if not provider_registry.is_enabled(model.provider):
            results.append({
                "model": name,
                "provider": model.provider,
                "skipped": True,
                "reason": "provider disabled",
            })
            continue

        adapter = get_adapter(model.provider)
        result = await smoke_one(model, adapter)
        results.append(result)

    # Print table
    print()
    print(f"{'Model':<22} {'Provider':<10} {'Complete':<10} {'Stream':<10} "
          f"{'TTFT':<8} {'Tokens':<12} {'Reasoning':<10} {'Answer'}")
    print("-" * 110)

    any_fail = False
    for r in results:
        if r.get("skipped"):
            print(f"{r['model']:<22} {r['provider']:<10} {'SKIP':<10} {'SKIP':<10} "
                  f"{'—':<8} {'—':<12} {'—':<10} {r.get('reason', '')}")
            continue

        c_ok = "OK" if r.get("complete_ok") else "FAIL"
        s_ok = "OK" if r.get("stream_ok") else "FAIL"
        ttft = str(r.get("stream_ttft_ms", "—"))
        tokens = f"{r.get('input_tokens', '?')}+{r.get('output_tokens', '?')}"
        reasoning = str(r.get("reasoning_tokens", 0))
        answer = r.get("complete_text", r.get("complete_error", ""))[:40]

        if not r.get("complete_ok") or not r.get("stream_ok"):
            any_fail = True

        print(f"{r['model']:<22} {r['provider']:<10} {c_ok:<10} {s_ok:<10} "
              f"{ttft:<8} {tokens:<12} {reasoning:<10} {answer}")

        if not r.get("complete_ok"):
            print(f"  └─ complete error: {r.get('complete_error', '')}")
        if not r.get("stream_ok"):
            print(f"  └─ stream error: {r.get('stream_error', '')}")

    print()
    total = len([r for r in results if not r.get("skipped")])
    passed = len([r for r in results if r.get("complete_ok") and r.get("stream_ok")])
    print(f"Result: {passed}/{total} models passed")

    if any_fail:
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
