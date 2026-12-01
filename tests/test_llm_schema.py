from scripts.llm import validate_relations

BODY = "Abulurd was mentored by Vorian Atreides. He was the son of Quentin Butler."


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
