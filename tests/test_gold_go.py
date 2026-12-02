from scripts.gold_go import extract_array, normalize_annotation, split_ids

KNOWN = {"arrakis", "paul-atreides", "dune"}
BY_TITLE = {"arrakis": "arrakis", "paul atreides": "paul-atreides", "dune": "dune"}


def test_normalize_maps_titles_and_drops_unknown_slugs():
    data = {
        "verdict": "fix",
        "question": "  Who is Paul?  ",
        "hops": 2,
        "type": "path",
        "gold_answer": "Paul Atreides",
        "gold_entry_ids": ["Paul Atreides", "not-a-slug"],
        "confidence": 1.7,
        "notes": "renamed",
    }

    result = normalize_annotation(data, KNOWN, BY_TITLE)

    assert result["gold_entry_ids"] == "paul-atreides"
    assert result["hops"] == 2 and result["type"] == "path"
    assert result["confidence"] == 1.0
    assert result["question"] == "Who is Paul?"


def test_normalize_drop_blanks_answer_and_ids():
    result = normalize_annotation(
        {"verdict": "drop", "gold_answer": "x", "gold_entry_ids": "arrakis", "hops": 9, "type": "weird"},
        KNOWN,
        BY_TITLE,
    )

    assert result["verdict"] == "drop"
    assert result["gold_answer"] == "" and result["gold_entry_ids"] == ""
    assert result["hops"] == 1 and result["type"] == "fact"


def test_extract_array_ignores_prose_and_fences():
    text = 'Here you go:\n```json\n[{"qid": "q1", "verdict": "keep"}]\n```\nDone.'

    assert extract_array(text) == [{"qid": "q1", "verdict": "keep"}]


def test_split_ids_accepts_lists_and_separators():
    assert split_ids(["a", "b"]) == ["a", "b"]
    assert split_ids("a, b;c") == ["a", "b", "c"]
