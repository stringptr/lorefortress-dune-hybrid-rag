from scripts.parse import chunk_text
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


def test_chunk_overlap_carries_previous_tail():
    text = "\n\n".join(f"Paragraph {i} " + "word " * 30 for i in range(10))
    chunks = chunk_text(text, target=250, overlap=40)
    assert len(chunks) > 1
    assert chunks[0][-20:] in chunks[1]


def test_build_chunks_accepts_explicit_chunking():
    entry = {
        **ENTRY,
        "lead": "\n\n".join("word " * 30 for _ in range(6)),
        "sections": [],
        "faq": [],
        "tldr": None,
    }
    chunks = build_chunks(entry, target=200, overlap=0)
    assert len(chunks) > 1
