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


import json

import pytest

from scripts import vector


def _entries(n=2):
    return [
        {"entry_id": f"e{i}", "title": f"E{i}", "lead": f"text {i}", "tldr": "", "sections": [],
         "url": "u", "modified": "2026-01-01", "word_count": 10}
        for i in range(n)
    ]


@pytest.fixture(autouse=True)
def _fresh_models():
    # model singletons are process-lifetime; tests must not leak fakes between cases
    vector.reset_models()
    yield
    vector.reset_models()


def test_embed_signature_stable_and_sensitive():
    entries = _entries()
    sig = vector.embed_signature(entries, None, 700, 0, "m")
    assert sig == vector.embed_signature(entries, None, 700, 0, "m") and len(sig) == 8
    assert vector.embed_signature(entries, None, 800, 0, "m") != sig
    assert vector.embed_signature(entries, None, 700, 100, "m") != sig
    assert vector.embed_signature(entries, 1, 700, 0, "m") != sig
    changed = _entries()
    changed[0]["word_count"] = 99
    assert vector.embed_signature(changed, None, 700, 0, "m") != sig


def test_current_collection_falls_back_to_base(tmp_path, monkeypatch):
    monkeypatch.setattr(vector.config, "DATA", tmp_path)
    assert vector.current_collection() == vector.config.QDRANT_COLLECTION
    (tmp_path / "embed_state.json").write_text(json.dumps({"collection": "chunks-abc"}), encoding="utf-8")
    assert vector.current_collection() == "chunks-abc"


class FakeCollections:
    def __init__(self, names, counts=None):
        self.names = names
        self.counts = dict(counts or {})

    def get_collections(self):
        return NS(collections=[NS(name=n) for n in self.names])

    def count(self, name):
        return NS(count=self.counts.get(name, 0))

    def upsert(self, name, points, wait=True):
        self.names.append(name)
        self.counts[name] = self.counts.get(name, 0) + len(points)

    def delete_collection(self, name):
        self.names = [n for n in self.names if n != name]


def test_embed_cache_hit_skips_model(tmp_path, monkeypatch):
    monkeypatch.setattr(vector.config, "DATA", tmp_path)
    entries = _entries()
    monkeypatch.setattr(vector, "load_entries", lambda limit=None: entries)
    sig = vector.embed_signature(entries, None, vector.config.CHUNK_TARGET,
                                 vector.config.CHUNK_OVERLAP, vector.config.EMBED_MODEL)

    client = FakeCollections([f"chunks-{sig}"], counts={f"chunks-{sig}": 42})
    monkeypatch.setattr(vector, "QdrantClient", lambda url: client)

    def boom(*args, **kwargs):
        raise AssertionError("model must not load on a cache hit")

    monkeypatch.setattr(vector, "TextEmbedding", boom)
    result = vector.embed()
    assert result["cached"] is True and result["points_in_collection"] == 42
    assert result["collection"] == f"chunks-{sig}"
    state = json.loads((tmp_path / "embed_state.json").read_text(encoding="utf-8"))
    assert state["collection"] == f"chunks-{sig}" and state["corpus_hash"]


def test_embed_rebuilds_when_collection_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(vector.config, "DATA", tmp_path)
    entries = _entries()
    monkeypatch.setattr(vector, "load_entries", lambda limit=None: entries)
    client = FakeCollections([])
    monkeypatch.setattr(vector, "QdrantClient", lambda url: client)

    class FakeVec:
        def tolist(self):
            return [0.1, 0.2, 0.3]

        def __len__(self):
            return 3

    class FakeModel:
        def embed(self, texts):
            return iter([FakeVec() for _ in texts])

    monkeypatch.setattr(vector, "TextEmbedding", lambda model_name: FakeModel())
    created = {}

    def fake_ensure(client, name, dim, recreate):
        created["name"] = name

    monkeypatch.setattr(vector, "ensure_collection", fake_ensure)
    result = vector.embed(limit=1)
    assert result["cached"] is False and result["collection"].startswith("chunks-")
    assert created["name"] == result["collection"]
    assert result["points_in_collection"] == result["chunks"]


def test_use_collection_accepts_signature(tmp_path, monkeypatch):
    monkeypatch.setattr(vector.config, "DATA", tmp_path)
    monkeypatch.setattr(vector, "QdrantClient", lambda url: FakeCollections(["chunks-abc12345"]))
    result = vector.use_collection("abc12345")
    assert result["active"] == "chunks-abc12345"
    assert vector.current_collection() == "chunks-abc12345"
    with pytest.raises(SystemExit):
        vector.use_collection("nope")


def test_list_collections_marks_active(tmp_path, monkeypatch):
    monkeypatch.setattr(vector.config, "DATA", tmp_path)
    monkeypatch.setattr(vector, "QdrantClient", lambda url: FakeCollections(["chunks", "chunks-abc12345"]))
    report = vector.list_collections()
    assert report["active"] == "chunks"
    names = {row["collection"]: row["active"] for row in report["collections"]}
    assert names == {"chunks": True, "chunks-abc12345": False}
