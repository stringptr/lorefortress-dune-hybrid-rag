from scripts import retrieval


def test_rrf_prefers_items_ranked_by_both():
    assert retrieval.rrf([["a", "b"], ["b", "c"]])[:2] == ["b", "a"]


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
