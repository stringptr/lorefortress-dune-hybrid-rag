import pytest

from scripts import bench, cli


def test_latency_ms_handles_empty():
    assert bench._latency_ms([]) == {"n": 0, "p50_ms": None, "p95_ms": None}


def test_traverse_reports_cold_and_warm(monkeypatch):
    calls: list[tuple] = []

    def fake_graph_entries(text, top_k, depth, index, driver=None):
        calls.append((depth, text))
        return ["arrakis"], ["arrakis", "caladan"]

    monkeypatch.setattr(bench, "load_entries", lambda: [{"entry_id": "arrakis", "title": "Arrakis"}])
    monkeypatch.setattr(bench.relations, "build_index", lambda entries: {"arrakis": "arrakis"})
    monkeypatch.setattr(bench.retrieval, "graph_entries", fake_graph_entries)
    result = bench.traverse("Who rules Arrakis?", depths=(1, 2), repeats=2, top_k=3)

    assert [row["depth"] for row in result["depths"]] == [1, 2]
    for row in result["depths"]:
        assert row["results"] == 2
        assert row["cold_ms"] is not None
        assert row["n"] == 2
        assert "error" not in row
    assert [depth for depth, _ in calls] == [1, 1, 1, 2, 2, 2]


def test_traverse_reports_unreachable_graph(monkeypatch):
    def boom(*args, **kwargs):
        raise ConnectionError("neo4j offline")

    monkeypatch.setattr(bench, "load_entries", lambda: [])
    monkeypatch.setattr(bench.relations, "build_index", lambda entries: {})
    monkeypatch.setattr(bench.retrieval, "graph_entries", boom)
    result = bench.traverse(depths=(1,), repeats=2)
    assert "ConnectionError" in result["depths"][0]["error"]


def test_stages_aggregates_timings(monkeypatch):
    monkeypatch.setattr(bench.evaluate, "read_queries", lambda limit: [{"question": "Who rules Arrakis?"}])
    monkeypatch.setattr(bench, "load_entries", lambda: [])

    def fake_retrieve(text, **kwargs):
        return {"results": [{"entry_id": "arrakis"}], "timings": {"vector_s": 0.1, "fusion_s": 0.01}}

    def fake_answer(text, **kwargs):
        return {"timings": {"llm_s": 0.5}}

    monkeypatch.setattr(bench.retrieval, "retrieve", fake_retrieve)
    monkeypatch.setattr(bench.generate, "answer", fake_answer)
    report = bench.stages(methods=("hybrid",), limit=1)
    stages = report["methods"]["hybrid"]["stages"]
    assert stages["vector_s"]["p50_ms"] == 100.0
    assert stages["llm_s"]["n"] == 1
    assert stages["retrieval_total_s"]["p50_ms"] == 110.0
    assert stages["total_s"]["p50_ms"] == 610.0
    assert report["methods"]["hybrid"]["errors"] == 0


def test_growth_is_blocked_without_confirmation():
    with pytest.raises(SystemExit):
        cli.main(["bench", "growth"])


def test_growth_latency_reports_p50_and_skips_errors(monkeypatch):
    queries = [{"question": "Who rules Arrakis?"}, {"question": "broken?"}]
    entries = [{"entry_id": "arrakis", "title": "Arrakis"}]

    def fake_retrieve(text, **kwargs):
        if "broken" in text:
            return {"results": [], "error": "ServiceUnavailable: down"}
        return {"results": [{"entry_id": "arrakis"}], "timings": {}}

    monkeypatch.setattr(bench.retrieval, "retrieve", fake_retrieve)
    report = bench._growth_latency(entries, queries, bm25=None)
    assert report["graph"]["n"] == 1
    assert report["graph"]["errors"] == 1
    assert report["hybrid"]["n"] == 1


def test_growth_latency_without_queries_is_a_note():
    assert bench._growth_latency([], [], bm25=None)["note"]


def test_queries_with_seeds_keeps_only_seedable_queries():
    # Growth latency must use queries whose seeds exist in the subset, else graph
    # answers without touching Neo4j and the curve measures nothing.
    entries = [{"entry_id": "arrakis", "title": "Arrakis"}]
    queries = [{"question": "Who rules Arrakis?"}, {"question": "Who betrayed Kaitain?"}]
    matched = bench._queries_with_seeds(entries, queries)
    assert [q["question"] for q in matched] == ["Who rules Arrakis?"]
    assert bench._queries_with_seeds([], queries) == []
