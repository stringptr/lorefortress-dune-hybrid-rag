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
