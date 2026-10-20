import asyncio
import math

import numpy as np
from sentence_transformers import CrossEncoder

from app.services.hybrid_search import ScoredChunk


class Reranker:
    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"):
        self.model = CrossEncoder(model_name)
        self.model_name = model_name

    def _score_pairs(
        self, query: str, chunks: list[ScoredChunk],
    ) -> list[tuple[ScoredChunk, float]]:
        if not chunks:
            return []
        pairs = [(query, c.text) for c in chunks]
        logits = self.model.predict(pairs)
        scores = [1.0 / (1.0 + math.exp(-float(l))) for l in logits]
        return list(zip(chunks, scores))

    async def rerank(
        self, query: str, chunks: list[ScoredChunk],
    ) -> list[tuple[ScoredChunk, float]]:
        scored = await asyncio.to_thread(self._score_pairs, query, chunks)
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored
