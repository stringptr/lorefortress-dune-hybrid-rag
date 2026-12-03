from scripts.llm import build_messages, validate_relations

BODY = "Abulurd was mentored by Vorian Atreides. He was the son of Quentin Butler."

ENTRY = {
    "entry_id": "abulurd-harkonnen",
    "title": "Abulurd Harkonnen",
    "url": "https://www.loremfortress.test/dune/abulurd-harkonnen",
    "body_text": BODY,
}


def test_build_messages_formats_the_prompt():
    messages = build_messages(ENTRY)
    system = messages[0]["content"]
    assert '{"relations"' in system
    assert "PARTICIPATED_IN" in system
    assert "Abulurd Harkonnen" in messages[1]["content"]


def test_valid_relation_requires_verbatim_evidence():
    payload = {
        "relations": [
            {
                "subject": "Abulurd Harkonnen",
                "relation": "HAS_MENTOR",
                "object": "Vorian Atreides",
                "evidence": "Abulurd was mentored by Vorian Atreides.",
                "confidence": 0.9,
            }
        ]
    }
    valid, rejected = validate_relations(payload, BODY)
    assert len(valid) == 1 and not rejected
    assert valid[0]["confidence"] == 0.9


def test_invalid_relation_enum_and_evidence_are_rejected():
    payload = {
        "relations": [
            {"subject": "A", "relation": "BEST_FRIENDS", "object": "B", "evidence": "A", "confidence": 1},
            {"subject": "A", "relation": "HAS_MENTOR", "object": "B", "evidence": "not in the text", "confidence": 1},
            {"subject": "", "relation": "HAS_MENTOR", "object": "B", "evidence": "A", "confidence": 1},
        ]
    }
    valid, rejected = validate_relations(payload, BODY)
    assert not valid
    assert len(rejected) == 3


def test_confidence_is_clamped():
    payload = {
        "relations": [
            {"subject": "A", "relation": "HAS_MENTOR", "object": "B", "evidence": "Abulurd", "confidence": 5}
        ]
    }
    valid, _ = validate_relations(payload, BODY)
    assert valid[0]["confidence"] == 1.0
