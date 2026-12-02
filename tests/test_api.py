import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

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

DETAIL = {
    "entry_id": "arrakis",
    "title": "Arrakis",
    "subtitle": None,
    "description": "A desert planet.",
    "url": "https://www.lorefortress.com/dune/arrakis",
    "word_count": 1200,
    "has_card": True,
    "categories": ["Planets"],
    "authors": ["Someone"],
    "facts": [{"key": "Type", "value": "Planet"}],
    "outgoing": [
        {
            "relation": "MENTIONS",
            "title": "Paul Atreides",
            "entry_id": "paul-atreides",
            "is_entry": True,
            "kind": None,
            "count": 3,
        }
    ],
    "incoming": [],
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


def test_entry_detail_returns_graph_data(monkeypatch):
    monkeypatch.setattr(main, "load_entry_detail", lambda entry_id: DETAIL)

    response = client.get("/api/entry/arrakis")

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Arrakis"
    assert body["facts"][0]["key"] == "Type"
    assert body["outgoing"][0]["entry_id"] == "paul-atreides"


def test_missing_entry_returns_404(monkeypatch):
    monkeypatch.setattr(main, "load_entry_detail", lambda entry_id: None)

    assert client.get("/api/entry/does-not-exist").status_code == 404


def test_entry_failure_maps_to_503(monkeypatch):
    def boom(entry_id):
        raise RuntimeError("neo4j down")

    monkeypatch.setattr(main, "load_entry_detail", boom)

    response = client.get("/api/entry/arrakis")

    assert response.status_code == 503
    assert "neo4j down" in response.json()["detail"]


def test_entries_endpoint_returns_page(monkeypatch):
    monkeypatch.setattr(
        main,
        "list_entries",
        lambda q, category, limit, offset: {
            "total": 433,
            "entries": [
                {
                    "entry_id": "arrakis",
                    "title": "Arrakis",
                    "subtitle": None,
                    "categories": ["Planets"],
                }
            ],
        },
    )

    response = client.get("/api/entries", params={"q": "arr", "category": "Planets"})

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 433
    assert body["entries"][0]["entry_id"] == "arrakis"


def test_entries_offset_validated():
    assert client.get("/api/entries", params={"offset": -1}).status_code == 422


def test_categories_endpoint_returns_counts(monkeypatch):
    monkeypatch.setattr(
        main,
        "run_query",
        lambda *args, **kwargs: [{"name": "Planets", "count": 3}],
    )

    response = client.get("/api/categories")

    assert response.status_code == 200
    assert response.json() == [{"name": "Planets", "count": 3}]
