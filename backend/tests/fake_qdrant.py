"""A tiny in-memory stand-in for the Qdrant calls used by ingestion, kb_version and BM25."""
from types import SimpleNamespace


class FakeQdrant:
    def __init__(self):
        self.points: dict = {}          # id -> SimpleNamespace(id, vector, payload)
        self.upserts = 0

    async def scroll(self, collection_name, limit=256, offset=None, with_payload=None, with_vectors=False):
        pts = [SimpleNamespace(id=p.id, payload=dict(p.payload)) for p in self.points.values()]
        return pts, None

    async def delete(self, collection_name, points_selector):
        wanted = points_selector.must[0].match.value
        self.points = {k: v for k, v in self.points.items() if v.payload.get("filename") != wanted}

    async def upsert(self, collection_name, points):
        self.upserts += 1
        for p in points:
            self.points[p.id] = SimpleNamespace(id=p.id, vector=p.vector, payload=dict(p.payload))


class FakeEmbedding:
    dimension = 3

    def embed(self, texts):
        return [[float(len(t) % 7), 0.0, 1.0] for t in texts]


class FakeBM25:
    def __init__(self):
        self.builds = 0

    async def build(self, qdrant, collection):
        self.builds += 1
        return len(qdrant.points)
