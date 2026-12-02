from scripts import relations


def _entry(entry_id, title, facts):
    return {"entry_id": entry_id, "title": title, "facts": facts}


ENTRIES = [
    _entry("abulurd-harkonnen", "Abulurd Harkonnen", [
        {"key": "Father", "value": "Quentin Butler"},
        {"key": "Mentor", "value": "Vorian Atreides"},
        {"key": "House", "value": "House Harkonnen"},
        {"key": "Died", "value": "Of fever, in exile on Lankiveil"},
    ]),
    _entry("house-harkonnen", "House Harkonnen", [
        {"key": "Notable rulers", "value": "Paul Atreides, Leto Atreides II"},
    ]),
    _entry("quentin-butler", "Quentin Butler", []),
    _entry("vorian-atreides", "Vorian Atreides", []),
    _entry("paul-atreides", "Paul Atreides", []),
    _entry("leto-atreides-ii", "Leto Atreides II", []),
]


def test_card_relations_resolve_and_direct():
    index = relations.build_index(ENTRIES)
    edges = relations.card_relations(ENTRIES[0], index)
    pairs = {(e["source"], e["label"], e["target"]) for e in edges}
    assert ("abulurd-harkonnen", "HAS_FATHER", "quentin-butler") in pairs
    assert ("abulurd-harkonnen", "HAS_MENTOR", "vorian-atreides") in pairs
    assert ("abulurd-harkonnen", "MEMBER_OF_HOUSE", "house-harkonnen") in pairs
    # free-text facts stay in Fact nodes, not semantic edges
    assert not any(e["target"] == "" for e in edges)


def test_rulers_edge_points_into_house():
    index = relations.build_index(ENTRIES)
    edges = relations.card_relations(ENTRIES[1], index)
    pairs = {(e["source"], e["label"], e["target"]) for e in edges}
    assert ("paul-atreides", "RULED", "house-harkonnen") in pairs
    assert ("leto-atreides-ii", "RULED", "house-harkonnen") in pairs


def test_alias_and_resolution_report():
    entries = ENTRIES + [_entry("arrakis", "Arrakis", [{"key": "Other names", "value": "Dune"}])]
    index = relations.build_index(entries)
    assert index["dune"] == "arrakis"
    report = relations.resolution_report(entries, index)
    assert report["relation_candidates"] > 0
    assert report["resolution_rate"] > 0.9


def test_manual_aliases_extend_index():
    entries = ENTRIES + [_entry("paul-atreides", "Paul Atreides", [])]
    index = relations.build_index(entries, aliases={"Muad'Dib": "paul-atreides", "Dune": "arrakis"})
    assert index[relations.normalize("Muad'Dib")] == "paul-atreides"
    assert index["dune"] == "arrakis"
    assert relations.alias_index({"Muad'Dib": "paul-atreides"}) == {
        relations.normalize("Muad'Dib"): "paul-atreides"
    }


def test_committed_aliases_point_to_real_entries():
    from scripts.parse import load_entries

    aliases = relations.load_aliases()
    assert aliases, "gold/aliases.json should not be empty"
    known = {e["entry_id"] for e in load_entries()}
    assert set(aliases.values()) <= known
