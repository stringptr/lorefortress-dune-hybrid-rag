from scripts.vector import build_chunks

ENTRY = {
    "entry_id": "arrakis",
    "title": "Arrakis",
    "url": "https://www.lorefortress.com/dune/arrakis",
    "lead": "Arrakis is the desert planet.",
    "tldr": "TL;DR Arrakis is the only source of spice.",
    "sections": [
        {"heading": "Geography", "text": "Dunes and rock."},
        {"heading": "History", "text": "Settled by Fremen."},
    ],
    "faq": [{"question": "What is Arrakis?", "answer": "A desert planet."}],
}


def test_build_chunks_keeps_entry_and_section_metadata():
    chunks = build_chunks(ENTRY)
    assert len(chunks) == 5
    assert {c["section"] for c in chunks} == {"lead", "tldr", "Geography", "History", "faq"}
    assert all(c["entry_id"] == "arrakis" for c in chunks)
    assert all(c["text"] for c in chunks)
