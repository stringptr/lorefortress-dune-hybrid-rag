import json
from types import SimpleNamespace

from scripts import llm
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


class FakeCompletion:
    def __init__(self, contents: list[str]):
        self.contents = contents
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        content = self.contents[min(len(self.calls) - 1, len(self.contents) - 1)]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def _relations_payload():
    return {
        "relations": [
            {"subject": "Abulurd Harkonnen", "relation": "HAS_MENTOR", "object": "Vorian Atreides",
             "evidence": "Abulurd was mentored by Vorian Atreides.", "confidence": 0.9}
        ]
    }


def test_extract_relations_strips_think_block():
    import json as _json

    client = FakeCompletion(["<think>reasoning</think>" + _json.dumps(_relations_payload())])
    payload, diag = llm.extract_relations(client, [{"role": "user", "content": "x"}])
    assert payload["relations"][0]["relation"] == "HAS_MENTOR"
    assert client.calls[0]["extra_body"] == {"think": False}
    assert diag["raw_repr"].startswith("'<think>")


def test_extract_relations_retries_when_thinking_ate_the_budget():
    import json as _json

    client = FakeCompletion(["<think>unfinished", _json.dumps(_relations_payload())])
    payload, diag = llm.extract_relations(client, [{"role": "user", "content": "x"}])
    assert payload["relations"]
    assert len(client.calls) == 2


def test_extract_relations_falls_back_when_think_rejected():
    class Server:
        def __init__(self):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
            self.calls = []

        def _create(self, **kwargs):
            self.calls.append(kwargs)
            if "extra_body" in kwargs:
                raise TypeError("unknown field think")
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"relations": []}'))])

    server = Server()
    payload, diag = llm.extract_relations(server, [{"role": "user", "content": "x"}])
    assert payload == {"relations": []}
    # variant 1 (think) rejected, variant 2 (json only) accepted; plain never needed
    assert [("extra_body" in c) for c in server.calls] == [True, False]


class LengthyCompletion(FakeCompletion):
    """Fake client whose responses always end with finish_reason=length."""

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        content = self.contents[min(len(self.calls) - 1, len(self.contents) - 1)]
        choice = SimpleNamespace(message=SimpleNamespace(content=content), finish_reason="length")
        return SimpleNamespace(choices=[choice], usage=SimpleNamespace(completion_tokens=3000))


def test_extract_relations_salvages_a_truncated_array():
    import json as _json

    relations = _relations_payload()["relations"]
    truncated = '{"relations": [' + ",".join(_json.dumps(r) for r in relations)
    truncated += ', {"subject": "X", "relation": "ALLY'
    client = LengthyCompletion([truncated])
    payload, diag = llm.extract_relations(client, [{"role": "user", "content": "x"}])
    assert payload["relations"] == relations
    assert diag["finish_reason"] == "length"


def test_extract_relations_rejects_truncated_garbage():
    client = LengthyCompletion(['{"relations": [{"subje'])
    payload, diag = llm.extract_relations(client, [{"role": "user", "content": "x"}])
    assert payload == {} and diag["finish_reason"] == "length"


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


def test_duplicate_triples_are_rejected_once_kept():
    payload = {
        "relations": [
            {"subject": "Abulurd", "relation": "HAS_MENTOR", "object": "Vorian Atreides",
             "evidence": "Abulurd was mentored by Vorian Atreides.", "confidence": 0.9},
            {"subject": "Abulurd", "relation": "HAS_MENTOR", "object": "Vorian Atreides",
             "evidence": "Abulurd was mentored by Vorian Atreides.", "confidence": 0.9},
            {"subject": "Abulurd", "relation": "HAS_FATHER", "object": "Quentin Butler",
             "evidence": "He was the son of Quentin Butler.", "confidence": 0.9},
        ]
    }
    valid, rejected = validate_relations(payload, BODY)
    assert len(valid) == 2
    assert [r["reason"] for r in rejected] == ["duplicate triple"]


def _enrich_setup(tmp_path, monkeypatch, cached_model: str) -> list:
    monkeypatch.setattr(llm.config, "LLM_CACHE", tmp_path / "llm")
    monkeypatch.setattr(llm.config, "ENRICH_MODEL", "m2")
    (tmp_path / "llm").mkdir()
    (tmp_path / "llm" / "a.json").write_text(
        json.dumps({"entry_id": "a", "model": cached_model, "relations": [], "rejected": []}),
        encoding="utf-8",
    )
    calls: list = []
    monkeypatch.setattr(llm, "extract_relations", lambda *a, **k: calls.append(1) or ({}, {}))
    monkeypatch.setattr(llm, "OpenAI", lambda **kwargs: SimpleNamespace())
    monkeypatch.setattr(llm, "load_entries", lambda limit=None: [
        {"entry_id": "a", "title": "A", "url": "u", "body_text": "b"}
    ])
    return calls


def test_enrich_cache_hit_skips_llm(tmp_path, monkeypatch):
    calls = _enrich_setup(tmp_path, monkeypatch, cached_model="m2")
    result = llm.enrich()
    assert result["cached"] == 1 and result["processed"] == 0
    assert calls == []  # a same-model cache hit must not call the LLM at all


def test_enrich_reextracts_pages_cached_by_another_model(tmp_path, monkeypatch):
    calls = _enrich_setup(tmp_path, monkeypatch, cached_model="m1")
    result = llm.enrich()
    assert result["cached"] == 0 and result["processed"] == 1 and len(calls) == 1
    # the overwritten cache now carries the active model
    page = json.loads((tmp_path / "llm" / "a.json").read_text(encoding="utf-8"))
    assert page["model"] == "m2"
