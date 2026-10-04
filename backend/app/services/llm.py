import json
from collections.abc import AsyncGenerator
from dataclasses import dataclass

import httpx

from app.services.retrieval import RetrievalResult

SYSTEM_PROMPT = (
    "You are a helpful assistant that answers questions about data structures "
    "and algorithms. Answer using ONLY the provided context documents. If the "
    "context doesn't contain enough information to answer, say 'I don't have "
    "enough information to answer this question.' Always cite which document "
    "your answer comes from."
)


@dataclass
class LLMResponse:
    answer: str
    model: str
    tokens_used: dict


def _build_context(chunks: list[RetrievalResult]) -> str:
    parts = []
    for i, chunk in enumerate(chunks, 1):
        parts.append(f"[Document {i} — {chunk.source_file}]\n{chunk.text}")
    return "\n\n".join(parts)


def _build_messages(query: str, chunks: list[RetrievalResult]) -> list[dict]:
    context = _build_context(chunks)
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {query}"},
    ]


async def generate_answer(
    query: str,
    chunks: list[RetrievalResult],
    base_url: str = "http://localhost:11434/v1",
    model: str = "llama3.2",
    api_key: str = "ollama",
) -> LLMResponse:
    messages = _build_messages(query, chunks)

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(
            f"{base_url}/chat/completions",
            headers=headers,
            json={
                "model": model,
                "messages": messages,
                "temperature": 0.3,
            },
        )
        response.raise_for_status()
        data = response.json()

    choice = data["choices"][0]["message"]["content"]
    usage = data.get("usage", {})

    return LLMResponse(
        answer=choice,
        model=model,
        tokens_used={
            "input": usage.get("prompt_tokens", 0),
            "output": usage.get("completion_tokens", 0),
        },
    )


async def stream_answer(
    query: str,
    chunks: list[RetrievalResult],
    base_url: str = "http://localhost:11434/v1",
    model: str = "llama3.2",
    api_key: str = "ollama",
) -> AsyncGenerator[str, None]:
    messages = _build_messages(query, chunks)

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    async with httpx.AsyncClient(timeout=120) as client:
        async with client.stream(
            "POST",
            f"{base_url}/chat/completions",
            headers=headers,
            json={
                "model": model,
                "messages": messages,
                "temperature": 0.3,
                "stream": True,
            },
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.startswith("data: "):
                    continue
                payload = line[6:]
                if payload.strip() == "[DONE]":
                    return
                try:
                    chunk = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                delta = chunk.get("choices", [{}])[0].get("delta", {})
                content = delta.get("content")
                if content:
                    yield content
