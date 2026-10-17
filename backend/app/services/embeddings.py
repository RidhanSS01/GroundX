from sentence_transformers import SentenceTransformer


class EmbeddingService:
    def __init__(self, model_name: str = "all-MiniLM-L6-v2", query_prefix: str = ""):
        self.model = SentenceTransformer(model_name)
        self.model_name = model_name
        self.query_prefix = query_prefix
        self.dimension = self.model.get_embedding_dimension()

    def embed(self, texts: str | list[str]) -> list[list[float]]:
        if isinstance(texts, str):
            texts = [texts]
        embeddings = self.model.encode(
            texts, convert_to_numpy=True, normalize_embeddings=True,
        )
        return embeddings.tolist()

    def embed_single(self, text: str) -> list[float]:
        return self.embed(text)[0]

    def embed_query(self, text: str) -> list[float]:
        """Embed a query with the configured prefix (for query→passage retrieval)."""
        return self.embed_single(self.query_prefix + text)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed documents/passages (no prefix — symmetric)."""
        return self.embed(texts)
