from types import SimpleNamespace as NS

import pytest

from scripts.vector import ensure_collection


class FakeClient:
    """Minimal Qdrant surface used by ensure_collection."""

    def __init__(self, dim: int | None = None):
        self.dim = dim
        self.created: list[int] = []
        self.deleted: list[str] = []

    def get_collections(self):
        items = [NS(name="chunks")] if self.dim is not None else []
        return NS(collections=items)

    def get_collection(self, name):
        return NS(config=NS(params=NS(vectors=NS(size=self.dim))))

    def delete_collection(self, name):
        self.deleted.append(name)
        self.dim = None

    def create_collection(self, name, vectors_config):
        self.created.append(vectors_config.size)
        self.dim = vectors_config.size


def test_creates_collection_when_missing():
    client = FakeClient()
    ensure_collection(client, "chunks", 768, recreate=False)
    assert client.created == [768]


def test_keeps_matching_collection():
    client = FakeClient(dim=768)
    ensure_collection(client, "chunks", 768, recreate=False)
    assert client.created == [] and client.deleted == []


def test_mismatch_requires_recreate():
    client = FakeClient(dim=384)
    with pytest.raises(SystemExit):
        ensure_collection(client, "chunks", 768, recreate=False)


def test_recreate_rebuilds_at_model_dim():
    client = FakeClient(dim=384)
    ensure_collection(client, "chunks", 768, recreate=True)
    assert client.deleted == ["chunks"]
    assert client.created == [768]


def test_chunks_for_entries_queries_per_entry(monkeypatch):
    from scripts import vector

    class SearchClient:
        def __init__(self, url):
            self.calls: list[str] = []

        def query_points(self, collection, query, query_filter, limit):
            entry_id = query_filter.must[0].match.any[0]
            self.calls.append(entry_id)
            return NS(points=[NS(payload={"entry_id": entry_id, "text": f"{entry_id}-{i}"})
                              for i in range(limit)])

    class FakeVec:
        def tolist(self):
            return [0.1]

    class FakeModel:
        def embed(self, texts):
            return iter([FakeVec()])

    monkeypatch.setattr(vector, "QdrantClient", SearchClient)
    monkeypatch.setattr(vector, "TextEmbedding", lambda model_name: FakeModel())
    chunks = vector.chunks_for_entries(["b", "a"], per_entry=2, query="Who rules Arrakis?")

    assert [c["entry_id"] for c in chunks] == ["b", "b", "a", "a"]
    assert chunks[0]["text"] == "b-0"
