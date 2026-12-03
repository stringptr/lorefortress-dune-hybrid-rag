import json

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
    assert body["body_available"] is False
    assert body["sections"] == []


def test_load_wiki_reads_parsed_entries(monkeypatch, tmp_path):
    row = {
        "entry_id": "arrakis",
        "lead": "A desert planet.",
        "tldr": "TL;DR dry.",
        "sections": [{"heading": "Geography", "text": "Sand and worms."}],
        "faq": [{"question": "Who rules?", "answer": "The Fremen."}],
        "sources": [{"name": "Dune", "description": "Frank Herbert, 1965"}],
    }
    (tmp_path / "entries.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    monkeypatch.setattr(main.config, "PARSED", tmp_path)

    body = main.load_wiki("arrakis")

    assert body["body_available"] is True
    assert body["sections"][0]["heading"] == "Geography"
    assert body["faq"][0]["question"] == "Who rules?"
    assert main.load_wiki("unknown")["body_available"] is False


def test_load_wiki_missing_file(monkeypatch, tmp_path):
    monkeypatch.setattr(main.config, "PARSED", tmp_path)

    assert main.load_wiki("arrakis")["body_available"] is False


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


def test_graph_endpoint_returns_nodes_and_edges(monkeypatch):
    seen = []

    def fake(cypher, limit=20, params=None):
        seen.append(cypher)
        if "RETURN a.entry_id AS source" in cypher:
            return [{"source": "a", "target": "b", "type": "MENTIONS", "kind": None, "count": 2}]
        return [
            {"id": "a", "title": "Arrakis", "degree": 5, "category": "Planets"},
            {"id": "b", "title": "Paul", "degree": 3, "category": "Characters"},
        ]

    monkeypatch.setattr(main, "run_query", fake)

    response = client.get("/api/graph?limit=10")

    assert response.status_code == 200
    body = response.json()
    assert [node["id"] for node in body["nodes"]] == ["a", "b"]
    assert body["edges"][0]["type"] == "MENTIONS"
    assert body["truncated"] is False


def test_graph_seed_uses_depth_and_reports_truncation(monkeypatch):
    calls = []

    def fake(cypher, limit=20, params=None):
        calls.append((cypher, params))
        if "RETURN a.entry_id AS source" in cypher:
            return []
        return [{"id": str(i), "title": f"E{i}", "degree": 0, "category": None} for i in range(11)]

    monkeypatch.setattr(main, "run_query", fake)

    response = client.get("/api/graph?seed=arrakis&depth=2&limit=10")

    assert response.status_code == 200
    body = response.json()
    assert body["truncated"] is True
    assert len(body["nodes"]) == 10
    cypher, params = calls[0]
    assert "*0..2" in cypher
    assert params["seed"] == "arrakis"


def test_graph_failure_maps_to_503(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("neo4j down")

    monkeypatch.setattr(main, "run_query", boom)

    response = client.get("/api/graph")

    assert response.status_code == 503
    assert "neo4j down" in response.json()["detail"]


RETRIEVED = {
    "results": [{"rank": 1, "entry_id": "arrakis", "title": "Arrakis"}],
    "timings": {"vector_s": 0.01},
}

ANSWERED = {
    "answer": "Arrakis is a desert planet (Arrakis).",
    "citations": ["arrakis"],
    "contexts": [{"entry_id": "arrakis", "section": "lead", "text": "Desert planet."}],
    "timings": {"llm_s": 0.2},
}


def test_ask_returns_answer_with_titles(monkeypatch):
    monkeypatch.setattr(main.retrieval, "retrieve", lambda *args, **kwargs: RETRIEVED)
    monkeypatch.setattr(main.generate, "answer", lambda *args, **kwargs: ANSWERED)

    response = client.post("/api/ask", json={"query": "Why is Arrakis important?"})

    assert response.status_code == 200
    body = response.json()
    assert body["answer"].startswith("Arrakis is a desert planet")
    assert body["citations"] == [
        {"rank": 1, "entry_id": "arrakis", "title": "Arrakis"}
    ]
    assert body["retrieved"][0]["title"] == "Arrakis"
    assert body["contexts"][0]["text"] == "Desert planet."


def test_health_reports_each_service(monkeypatch):
    monkeypatch.setattr(main, "check_qdrant", lambda: {"ok": True, "points": 10, "collection": "chunks"})
    monkeypatch.setattr(main, "check_neo4j", lambda: {"ok": False, "error": "bolt down"})
    monkeypatch.setattr(main, "check_llm", lambda: {"ok": True, "model": "qwen"})

    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["points"] == 10
    assert body["services"]["neo4j"]["error"] == "bolt down"
    assert body["services"]["llm"]["ok"] is True


def test_ask_closed_book_skips_retrieval(monkeypatch):
    def never(*args, **kwargs):
        raise AssertionError("retrieval should not run for closed-book")

    monkeypatch.setattr(main.retrieval, "retrieve", never)
    monkeypatch.setattr(
        main.generate,
        "answer",
        lambda *args, **kwargs: {"answer": "A desert planet.", "citations": [], "timings": {}},
    )

    response = client.post("/api/ask", json={"query": "Arrakis?", "mode": "closed-book"})

    assert response.status_code == 200
    assert response.json()["retrieved"] == []


def test_ask_failure_maps_to_503(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("qdrant down")

    monkeypatch.setattr(main.retrieval, "retrieve", boom)

    response = client.post("/api/ask", json={"query": "Arrakis?"})

    assert response.status_code == 503
    assert "qdrant down" in response.json()["detail"]


def test_gold_queries_hide_gold_answer(monkeypatch):
    monkeypatch.setattr(
        main.evaluation,
        "read_queries",
        lambda: [
            {
                "qid": "q1",
                "question": "Who rules Arrakis?",
                "hops": "1",
                "type": "factoid",
                "gold_answer": "House Atreides",
                "gold_entry_ids": "house-atreides",
            }
        ],
    )

    response = client.get("/api/gold/queries")

    assert response.status_code == 200
    assert response.json() == [
        {"qid": "q1", "question": "Who rules Arrakis?", "hops": "1", "type": "factoid"}
    ]


def test_evaluate_returns_records(monkeypatch, tmp_path):
    output = tmp_path / "ui.jsonl"
    output.write_text('{"qid": "q1", "recall@5": 1.0}\n', encoding="utf-8")

    def fake_evaluate(**kwargs):
        assert kwargs["generate_answers"] is True
        assert kwargs["judge"] is False
        return {
            "method": kwargs["method"],
            "queries": 1,
            "summary": {"recall@5": 1.0},
            "output": str(output),
        }

    monkeypatch.setattr(main.evaluation, "evaluate", fake_evaluate)

    response = client.post(
        "/api/evaluate", json={"method": "hybrid", "limit": 1, "generate": True}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["records"][0]["qid"] == "q1"
    assert body["summary"]["recall@5"] == 1.0


def test_evaluate_failure_maps_to_503(monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("llm down")

    monkeypatch.setattr(main.evaluation, "evaluate", boom)

    response = client.post("/api/evaluate", json={"method": "hybrid", "limit": 1})

    assert response.status_code == 503
    assert "llm down" in response.json()["detail"]
