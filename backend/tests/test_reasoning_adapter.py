"""Tests for reasoning model support in OpenAICompatibleAdapter."""
import json

import httpx
import pytest
import respx

from app.adapters.openai_compatible import OpenAICompatibleAdapter, ProviderTimeouts


MESSAGES = [
    {"role": "system", "content": "You are helpful."},
    {"role": "user", "content": "Hello"},
]


def _adapter():
    return OpenAICompatibleAdapter(
        provider_name="test",
        base_url="https://api.test.com/v1",
        api_key="test-key",
        timeouts=ProviderTimeouts(connect_s=5, first_token_s=10, total_s=30),
    )


@pytest.mark.asyncio
class TestReasoningParams:
    @respx.mock
    async def test_gpt_oss_sends_effort_and_include_reasoning(self):
        adapter = _adapter()
        route = respx.post("https://api.test.com/v1/chat/completions")
        route.mock(return_value=httpx.Response(200, json={
            "choices": [{"message": {"content": "Answer"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }))

        await adapter.complete(
            MESSAGES, "openai/gpt-oss-120b",
            reasoning={"effort": "low", "include_reasoning": False},
        )

        body = json.loads(route.calls[0].request.content)
        assert body["reasoning_effort"] == "low"
        assert body["include_reasoning"] is False
        assert "reasoning_format" not in body

    @respx.mock
    async def test_qwen_sends_effort_none(self):
        adapter = _adapter()
        route = respx.post("https://api.test.com/v1/chat/completions")
        route.mock(return_value=httpx.Response(200, json={
            "choices": [{"message": {"content": "Answer"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }))

        await adapter.complete(
            MESSAGES, "qwen/qwen3.8-27b",
            reasoning={"effort": "none"},
        )

        body = json.loads(route.calls[0].request.content)
        assert body["reasoning_effort"] == "none"
        assert "include_reasoning" not in body
        assert "reasoning_format" not in body

    @respx.mock
    async def test_no_reasoning_params_for_non_reasoning_model(self):
        adapter = _adapter()
        route = respx.post("https://api.test.com/v1/chat/completions")
        route.mock(return_value=httpx.Response(200, json={
            "choices": [{"message": {"content": "Answer"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }))

        await adapter.complete(MESSAGES, "gemma-4-26b-it")

        body = json.loads(route.calls[0].request.content)
        assert "reasoning_effort" not in body
        assert "include_reasoning" not in body
        assert "reasoning_format" not in body


@pytest.mark.asyncio
class TestSystemPromptMode:
    @respx.mock
    async def test_user_mode_merges_system_into_first_user(self):
        adapter = _adapter()
        route = respx.post("https://api.test.com/v1/chat/completions")
        route.mock(return_value=httpx.Response(200, json={
            "choices": [{"message": {"content": "OK"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        }))

        await adapter.complete(
            MESSAGES, "openai/gpt-oss-120b",
            system_prompt_mode="user",
        )

        body = json.loads(route.calls[0].request.content)
        msgs = body["messages"]
        assert all(m["role"] != "system" for m in msgs)
        assert "You are helpful." in msgs[0]["content"]
        assert "Hello" in msgs[0]["content"]

    @respx.mock
    async def test_system_mode_keeps_system_message(self):
        adapter = _adapter()
        route = respx.post("https://api.test.com/v1/chat/completions")
        route.mock(return_value=httpx.Response(200, json={
            "choices": [{"message": {"content": "OK"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        }))

        await adapter.complete(
            MESSAGES, "model",
            system_prompt_mode="system",
        )

        body = json.loads(route.calls[0].request.content)
        roles = [m["role"] for m in body["messages"]]
        assert "system" in roles


@pytest.mark.asyncio
class TestReasoningFiltering:
    @respx.mock
    async def test_message_reasoning_field_not_in_output(self):
        adapter = _adapter()
        respx.post("https://api.test.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, json={
                "choices": [{"message": {
                    "content": "The answer is 42.",
                    "reasoning": "Let me think about this carefully...",
                }}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 20,
                          "completion_tokens_details": {"reasoning_tokens": 15}},
            }),
        )

        resp = await adapter.complete(MESSAGES, "model")
        assert resp.text == "The answer is 42."
        assert "think" not in resp.text.lower()
        assert resp.reasoning_tokens == 15

    @respx.mock
    async def test_think_tags_stripped_from_content(self):
        adapter = _adapter()
        respx.post("https://api.test.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, json={
                "choices": [{"message": {
                    "content": "<think>internal reasoning</think>Clean answer",
                }}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 20},
            }),
        )

        resp = await adapter.complete(MESSAGES, "model")
        assert resp.text == "Clean answer"

    @respx.mock
    async def test_stream_skips_reasoning_delta(self):
        adapter = _adapter()
        lines = [
            'data: {"choices":[{"delta":{"reasoning":"thinking..."}}]}',
            'data: {"choices":[{"delta":{"content":"Hello"}}]}',
            'data: {"choices":[{"delta":{"reasoning_content":"more thinking"}}]}',
            'data: {"choices":[{"delta":{"content":" world"}}]}',
            "data: [DONE]",
        ]
        respx.post("https://api.test.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, text="\n".join(lines),
                                       headers={"content-type": "text/event-stream"}),
        )

        tokens = []
        async for t in adapter.stream(MESSAGES, "model"):
            tokens.append(t)
        assert tokens == ["Hello", " world"]

    @respx.mock
    async def test_stream_strips_think_tags_in_content(self):
        adapter = _adapter()
        lines = [
            'data: {"choices":[{"delta":{"content":"<think>reasoning"}}]}',
            'data: {"choices":[{"delta":{"content":"</think>Answer"}}]}',
            "data: [DONE]",
        ]
        respx.post("https://api.test.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, text="\n".join(lines),
                                       headers={"content-type": "text/event-stream"}),
        )

        tokens = []
        async for t in adapter.stream(MESSAGES, "model"):
            tokens.append(t)
        assert "".join(tokens) == "Answer"

    @respx.mock
    async def test_reasoning_tokens_from_usage(self):
        adapter = _adapter()
        respx.post("https://api.test.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, json={
                "choices": [{"message": {"content": "answer"}}],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 25,
                    "completion_tokens_details": {"reasoning_tokens": 20},
                },
            }),
        )

        resp = await adapter.complete(MESSAGES, "model")
        assert resp.reasoning_tokens == 20


class TestConfigValidation:
    def test_include_reasoning_and_format_rejected(self):
        """Registry rejects a model with both include_reasoning and format."""
        from app.services.registry import ModelRegistry
        import tempfile, os

        models_yaml = """
models:
  bad-model:
    provider: groq
    model_id: bad-model-id
    display_name: "Bad"
    reasoning: {include_reasoning: false, format: parsed}
"""
        routing_yaml = """
routing:
  default:
    policy: ordered
    candidates: [bad-model]
"""
        with tempfile.TemporaryDirectory() as d:
            mp = os.path.join(d, "models.yaml")
            rp = os.path.join(d, "routing.yaml")
            with open(mp, "w") as f:
                f.write(models_yaml)
            with open(rp, "w") as f:
                f.write(routing_yaml)
            reg = ModelRegistry(mp, rp)
            assert "bad-model" not in reg.models

    def test_invalid_concrete_override_fails_validation(self):
        """Route with concrete override not in allowed_efforts fails reload."""
        from app.services.registry import ModelRegistry
        import tempfile, os

        models_yaml = """
models:
  gpt-oss:
    provider: groq
    model_id: openai/gpt-oss-120b
    display_name: "GPT-OSS"
    reasoning: {effort: low, allowed_efforts: [low, medium, high]}
"""
        routing_yaml = """
routing:
  hyde:
    policy: fastest
    reasoning_effort_override: none
    candidates: [gpt-oss]
"""
        with tempfile.TemporaryDirectory() as d:
            mp = os.path.join(d, "models.yaml")
            rp = os.path.join(d, "routing.yaml")
            with open(mp, "w") as f:
                f.write(models_yaml)
            with open(rp, "w") as f:
                f.write(routing_yaml)
            reg = ModelRegistry(mp, rp)
            assert len(reg.models) == 0
            assert len(reg.routes) == 0

    def test_minimum_override_passes_validation(self):
        """Symbolic 'minimum' override always passes validation."""
        from app.services.registry import ModelRegistry
        import tempfile, os

        models_yaml = """
models:
  gpt-oss:
    provider: groq
    model_id: openai/gpt-oss-120b
    display_name: "GPT-OSS"
    reasoning: {effort: low, allowed_efforts: [low, medium, high]}
"""
        routing_yaml = """
routing:
  hyde:
    policy: fastest
    reasoning_effort_override: minimum
    candidates: [gpt-oss]
"""
        with tempfile.TemporaryDirectory() as d:
            mp = os.path.join(d, "models.yaml")
            rp = os.path.join(d, "routing.yaml")
            with open(mp, "w") as f:
                f.write(models_yaml)
            with open(rp, "w") as f:
                f.write(routing_yaml)
            reg = ModelRegistry(mp, rp)
            assert "gpt-oss" in reg.models
            assert "hyde" in reg.routes

    def test_non_reasoning_model_ignores_override(self):
        """Non-reasoning models in a route with override don't cause validation failure."""
        from app.services.registry import ModelRegistry
        import tempfile, os

        models_yaml = """
models:
  local-llama:
    provider: ollama
    model_id: llama3.2
    display_name: "Llama Local"
"""
        routing_yaml = """
routing:
  hyde:
    policy: fastest
    reasoning_effort_override: none
    candidates: [local-llama]
"""
        with tempfile.TemporaryDirectory() as d:
            mp = os.path.join(d, "models.yaml")
            rp = os.path.join(d, "routing.yaml")
            with open(mp, "w") as f:
                f.write(models_yaml)
            with open(rp, "w") as f:
                f.write(routing_yaml)
            reg = ModelRegistry(mp, rp)
            assert "local-llama" in reg.models
            assert "hyde" in reg.routes

    def test_reload_keeps_previous_config_on_validation_failure(self):
        """Failed reload preserves previous valid config."""
        from app.services.registry import ModelRegistry
        import tempfile, os

        valid_models = """
models:
  model-a:
    provider: groq
    model_id: id-a
    display_name: "A"
    reasoning: {effort: low, allowed_efforts: [low, medium, high]}
"""
        valid_routing = """
routing:
  default:
    policy: ordered
    candidates: [model-a]
"""
        invalid_routing = """
routing:
  hyde:
    policy: fastest
    reasoning_effort_override: none
    candidates: [model-a]
"""
        with tempfile.TemporaryDirectory() as d:
            mp = os.path.join(d, "models.yaml")
            rp = os.path.join(d, "routing.yaml")
            with open(mp, "w") as f:
                f.write(valid_models)
            with open(rp, "w") as f:
                f.write(valid_routing)
            reg = ModelRegistry(mp, rp)
            assert "model-a" in reg.models
            assert "default" in reg.routes

            with open(rp, "w") as f:
                f.write(invalid_routing)
            result = reg.reload()
            assert result is False
            assert "model-a" in reg.models
            assert "default" in reg.routes


class TestMinimumResolution:
    def test_minimum_resolves_gpt_oss(self):
        from app.services.gateway.orchestrator import _build_reasoning_kwargs
        from app.services.registry import ModelConfig
        model = ModelConfig(
            name="gpt-oss", provider="groq", model_id="openai/gpt-oss-120b",
            display_name="GPT-OSS",
            reasoning={"effort": "low", "include_reasoning": False},
            allowed_efforts=["low", "medium", "high"],
        )
        result = _build_reasoning_kwargs(model, "minimum")
        assert result["effort"] == "low"

    def test_minimum_resolves_qwen(self):
        from app.services.gateway.orchestrator import _build_reasoning_kwargs
        from app.services.registry import ModelConfig
        model = ModelConfig(
            name="qwen", provider="groq", model_id="qwen/qwen3.8-27b",
            display_name="Qwen",
            reasoning={"effort": "none"},
            allowed_efforts=["none", "default", "low", "medium", "high"],
        )
        result = _build_reasoning_kwargs(model, "minimum")
        assert result["effort"] == "none"

    def test_minimum_resolves_gemini_3x(self):
        from app.services.gateway.orchestrator import _build_reasoning_kwargs
        from app.services.registry import ModelConfig
        model = ModelConfig(
            name="gemini-lite", provider="gemini",
            model_id="gemini-3.5-flash-lite", display_name="Gemini Lite",
            reasoning={"effort": "low"},
            allowed_efforts=["low", "medium", "high"],
        )
        result = _build_reasoning_kwargs(model, "minimum")
        assert result["effort"] == "low"

    def test_minimum_resolves_gemini_25(self):
        from app.services.gateway.orchestrator import _build_reasoning_kwargs
        from app.services.registry import ModelConfig
        model = ModelConfig(
            name="gemini-flash", provider="gemini",
            model_id="gemini-2.5-flash", display_name="Gemini Flash",
            reasoning={"effort": "none"},
            allowed_efforts=["none", "low", "medium", "high"],
        )
        result = _build_reasoning_kwargs(model, "minimum")
        assert result["effort"] == "none"

    def test_non_reasoning_model_ignores_minimum(self):
        from app.services.gateway.orchestrator import _build_reasoning_kwargs
        from app.services.registry import ModelConfig
        model = ModelConfig(
            name="local", provider="ollama", model_id="llama3.2",
            display_name="Local",
        )
        result = _build_reasoning_kwargs(model, "minimum")
        assert result == {}


class TestInlineTagsConfig:
    ROUTING = """
routing:
  default:
    policy: ordered
    candidates: [m]
"""

    def _registry(self, tmp_path, reasoning_line):
        from app.services.registry import ModelRegistry

        models = f"""
models:
  m:
    provider: groq
    model_id: m-id
    display_name: "M"
    {reasoning_line}
"""
        (tmp_path / "models.yaml").write_text(models)
        (tmp_path / "routing.yaml").write_text(self.ROUTING)
        return ModelRegistry(str(tmp_path / "models.yaml"), str(tmp_path / "routing.yaml"))

    def test_inline_tags_are_carried_in_the_reasoning_config(self, tmp_path):
        reg = self._registry(tmp_path, "reasoning: {inline_tags: [think, thought]}")
        assert reg.models["m"].reasoning["inline_tags"] == ["think", "thought"]

    def test_inline_tags_are_not_sent_to_the_provider(self):
        from app.adapters.openai_compatible import OpenAICompatibleAdapter

        body: dict = {}
        OpenAICompatibleAdapter._apply_reasoning_params(body, {"inline_tags": ["think", "thought"]})
        assert body == {}

    def test_invalid_tag_name_fails_validation_and_keeps_the_previous_config(self, tmp_path):
        reg = self._registry(tmp_path, "reasoning: {inline_tags: [think]}")
        (tmp_path / "models.yaml").write_text(
            "models:\n  m:\n    provider: groq\n    model_id: x\n    display_name: M\n    reasoning: {inline_tags: ['<bad>']}\n"
        )
        assert reg.reload() is False
        assert reg.models["m"].model_id == "m-id"

    def test_shipped_models_yaml_gives_gemma_the_thought_tag(self):
        import yaml

        data = yaml.safe_load(open("../config/models.yaml"))
        assert data["models"]["gemma4-26b"]["reasoning"]["inline_tags"] == ["think", "thought"]
