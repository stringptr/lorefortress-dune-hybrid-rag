from pathlib import Path

from scripts.parse import chunk_text, parse_entry

FIXTURE = Path(__file__).parent / "fixtures" / "abulurd-harkonnen.html"


def test_parse_entry_fields():
    entry = parse_entry(FIXTURE)
    assert entry["entry_id"] == "abulurd-harkonnen"
    assert entry["title"] == "Abulurd Harkonnen"
    assert entry["subtitle"] == "the exile who began the feud"
    assert entry["author"] == "Dom"
    assert entry["published"] == "2026-05-31"
    assert entry["categories"] == ["House Harkonnen", "Characters"]
    assert entry["has_card"] is True
    assert {f["key"]: f["value"] for f in entry["facts"]}["Father"] == "Quentin Butler"
    assert entry["sources"] == [{"name": "Dune (appendix)", "description": "Frank Herbert, 1965"}]


def test_parse_sections_and_links():
    entry = parse_entry(FIXTURE)
    assert [s["heading"] for s in entry["sections"]] == ["intro", "Early life", "Exile"]
    assert "Vorian Atreides" in entry["sections"][0]["text"]
    assert "Quentin Butler" in entry["sections"][0]["text"]
    assert entry["tldr"].startswith("TL;DR")
    assert entry["faq"] == [
        {"question": "Who is Abulurd Harkonnen?", "answer": "A commander exiled after the Battle of Corrin."}
    ]
    # prose links only: no nav, category, or self links
    assert entry["prose_links"] == [
        "butlerian-jihad",
        "vorian-atreides",
        "quentin-butler",
        "battle-of-corrin",
    ]
    assert entry["followed_from"] == ["xavier-harkonnen"]
    assert entry["mentioned_in"] == ["atreides-harkonnen-feud"]
    assert entry["word_count"] > 20


def test_chunk_text_respects_target():
    text = "\n\n".join(f"Paragraph {i} " + "word " * 40 for i in range(20))
    chunks = chunk_text(text, target=300)
    assert len(chunks) > 1
    assert all(chunk.strip() for chunk in chunks)
    assert all(len(chunk) < 700 for chunk in chunks)
    assert "Paragraph 0" in chunks[0]
