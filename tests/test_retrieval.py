from scripts import retrieval

import pytest


@pytest.fixture(autouse=True)
def _fresh_driver():
    # the driver singleton is process-lifetime; tests must not leak fakes between cases
    retrieval.reset_driver()
    yield
    retrieval.reset_driver()


def test_rrf_prefers_items_ranked_by_both():
    assert retrieval.rrf([["a", "b"], ["b", "c"]])[:2] == ["b", "a"]


def test_rrf_weights_let_a_ranking_dominate():
    rankings = [["v1", "v2"], ["g1", "g2"]]
    # Equal weights tie at every rank position; alphabetical tie-break puts g1 first.
    assert retrieval.rrf(rankings)[0] == "g1"
    # Halving the graph weight lets vector entries lead; quintupling it flips the order.
    assert retrieval.rrf(rankings, weights=[1.0, 0.4])[0] == "v1"
    assert retrieval.rrf(rankings, weights=[1.0, 5.0])[0] == "g1"


def test_rrf_default_weights_match_plain_rrf():
    rankings = [["a", "b", "c"], ["b", "d"]]
    assert retrieval.rrf(rankings, weights=[1.0, 1.0]) == retrieval.rrf(rankings)


def test_link_query_matches_whole_phrases_only():
    index = {"paul atreides": "paul-atreides", "arrakis": "arrakis", "ark": "ark"}
    assert retrieval.link_query("Who rules Arrakis?", index) == ["arrakis"]
    assert retrieval.link_query("Tell me about Paul Atreides", index) == ["paul-atreides"]


def test_bm25_ranks_the_matching_entry():
    entries = [
        {"entry_id": "arrakis", "title": "Arrakis", "lead": "The spice melange planet.",
         "tldr": "", "body_text": "spice spice sand"},
        {"entry_id": "atreides", "title": "House Atreides", "lead": "A noble house.",
         "tldr": "", "body_text": "duke leto"},
    ]
    model = retrieval.BM25(entries)
    assert model.search("melange", top_k=2)[0] == "arrakis"
    assert model.search("unknown-term", top_k=2) == []


def test_retrieve_bm25_returns_titled_results():
    entries = [
        {"entry_id": "arrakis", "title": "Arrakis", "lead": "spice", "tldr": "", "body_text": ""},
    ]
    result = retrieval.retrieve("spice", method="bm25", top_k=3, entries=entries)
    assert result["results"][0]["entry_id"] == "arrakis"
    assert result["results"][0]["title"] == "Arrakis"
    assert "error" not in result


def test_graph_triples_skip_empty_seeds():
    assert retrieval.graph_triples([]) == []


def test_path_filters_split_interior_entry_from_entity_endpoint():
    # graph_entries keeps every node Entry: an unresolved Entity hub (entity:human,
    # 61 HAS_SPECIES after reload) would bridge unrelated entries (recall@3=0.09 bug).
    assert retrieval.ENTRY_ONLY_PATH_FILTER == "all(n IN nodes(p) WHERE n:Entry)"
    # graph_triples may end on an Entity (coalesced name in the context) but its
    # interior must stay Entry.
    assert "n:Entry OR n:Entity" in retrieval.ENTITY_ENDPOINT_PATH_FILTER
    assert "all(n IN nodes(p)[0..-2] WHERE n:Entry)" in retrieval.ENTITY_ENDPOINT_PATH_FILTER


def test_graph_triples_cypher_carries_the_filter(monkeypatch):
    captured = {}

    class FakeResult:
        def __iter__(self):
            return iter([{"subject": "A", "relation": "HAS_FATHER", "key": "", "target": "B"}])

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def run(self, cypher, **kwargs):
            captured["cypher"] = cypher
            captured["kwargs"] = kwargs
            return FakeResult()

    class FakeDriver:
        @classmethod
        def driver(cls, uri, auth=None):
            return cls()

        def session(self):
            return FakeSession()

        def close(self):
            pass

    monkeypatch.setattr(retrieval, "GraphDatabase", FakeDriver)
    triples = retrieval.graph_triples(["arrakis"], depth=2)
    assert captured["kwargs"]["seeds"] == ["arrakis"]
    assert "all(n IN nodes(p) WHERE n:Entry OR n:Entity)" in captured["cypher"]
    assert "all(n IN nodes(p)[0..-2] WHERE n:Entry)" in captured["cypher"]
    assert triples[0]["subject"] == "A"


def test_graph_entries_filters_and_ranks(monkeypatch):
    captured = {}

    class FakeResult:
        def __iter__(self):
            return iter([
                {"entry_id": "caladan", "distance": 2},
                {"entry_id": "arrakis", "distance": 1},
            ])

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def run(self, cypher, **kwargs):
            captured["cypher"] = cypher
            captured["kwargs"] = kwargs
            return FakeResult()

    class FakeDriver:
        @classmethod
        def driver(cls, uri, auth=None):
            return cls()

        def __init__(self):
            pass

        def session(self):
            return FakeSession()

        def close(self):
            pass

    monkeypatch.setattr(retrieval, "GraphDatabase", FakeDriver)
    monkeypatch.setattr(retrieval, "load_entries", lambda: [])
    seeds, ranked = retrieval.graph_entries(
        "Who rules Arrakis?", top_k=5, depth=2, index={"arrakis": "arrakis"}
    )

    assert seeds == ["arrakis"]
    assert ranked[0] == "arrakis" and "caladan" in ranked
    assert "all(n IN nodes(p) WHERE n:Entry)" in captured["cypher"]
    assert "n:Entity" not in captured["cypher"]
    assert captured["kwargs"]["seeds"] == ["arrakis"]


def test_graph_entries_skips_corpus_load_when_index_given(monkeypatch):
    captured = {}

    class FakeResult:
        def __iter__(self):
            return iter([{"entry_id": "arrakis", "distance": 1}])

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def run(self, cypher, **kwargs):
            captured["cypher"] = cypher
            return FakeResult()

    class FakeDriver:
        @classmethod
        def driver(cls, uri, auth=None):
            return cls()

        def __init__(self):
            pass

        def session(self):
            return FakeSession()

        def close(self):
            pass

    def boom(*args, **kwargs):
        raise AssertionError("load_entries must not run when an index is provided")

    monkeypatch.setattr(retrieval, "GraphDatabase", FakeDriver)
    monkeypatch.setattr(retrieval, "load_entries", boom)
    retrieval.graph_entries("Arrakis", top_k=5, depth=2, index={"arrakis": "arrakis"})
    assert captured["cypher"]
