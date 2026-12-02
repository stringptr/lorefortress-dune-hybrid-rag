from fastapi.testclient import TestClient

from api import main

client = TestClient(main.app)

HIT = {
    "score": 0.81,
    "entry_id": "arrakis",
    "title": "Arrakis",
    "section": "lead",
    "text": "Arrakis is a desert planet.",
    "url": "https://www.lorefortress.com/dune/arrakis",
}


def test_search_returns_hits(monkeypatch):
    monkeypatch.setattr(main, "search", lambda text, top_k=5, rerank=None: [HIT])

    response = client.post("/api/search", json={"query": "Arrakis", "top_k": 3})

    assert response.status_code == 200
    body = response.json()
    assert body["query"] == "Arrakis"
    assert body["hits"][0]["entry_id"] == "arrakis"


def test_empty_query_rejected():
    assert client.post("/api/search", json={"query": ""}).status_code == 422


def test_search_failure_maps_to_503(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("qdrant down")

    monkeypatch.setattr(main, "search", boom)

    response = client.post("/api/search", json={"query": "Arrakis"})

    assert response.status_code == 503
    assert "qdrant down" in response.json()["detail"]
