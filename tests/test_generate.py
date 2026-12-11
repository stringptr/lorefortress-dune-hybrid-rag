from types import SimpleNamespace

import pytest

from scripts import generate


class StubClient:
    def __init__(self, content: str = "An answer (Arrakis)"):
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self._content = content

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self._content))])


CHUNKS = [
    {"entry_id": "arrakis", "title": "Arrakis", "section": "lead", "text": "Desert planet."},
    {"entry_id": "arrakis", "title": "Arrakis", "section": "body", "text": "Spice."},
    {"entry_id": "paul-atreides", "title": "Paul Atreides", "section": "lead", "text": "Duke."},
]


def test_build_context_labels_and_truncates():
    context = generate.build_context(CHUNKS, max_chars=40)
    assert context.startswith("[1] Arrakis (arrakis, lead)")
    assert "[2]" not in context


def test_build_context_appends_graph_triples():
    triples = [{"subject": "A", "relation": "MENTIONS", "key": "", "target": "B"}]
    context = generate.build_context(CHUNKS[:1], triples=triples)
    assert "Graph relations:" in context
    assert "- A -[MENTIONS]-> B" in context


def test_generate_includes_triples_in_prompt():
    client = StubClient('{"answer": "B"}')
    triples = [{"subject": "A", "relation": "HAS_FATHER", "key": "Father", "target": "B"}]
    result = generate.generate("q", chunks=CHUNKS[:1], mode="rag", client=client, triples=triples)
    prompt = client.calls[0]["messages"][-1]["content"]
    assert "- A -[HAS_FATHER: Father]-> B" in prompt
    # RAGAS consumes context_texts: the triples the generator saw must be in there
    assert result["contexts"][-1]["entry_id"] == "graph-triples"
    assert "- A -[HAS_FATHER: Father]-> B" in result["contexts"][-1]["text"]


def test_answer_fetches_triples_when_enabled(monkeypatch):
    monkeypatch.setattr(generate, "chunks_for_entries", lambda ids, per_entry, query: CHUNKS[:1])
    seen = {}

    def fake_triples(ids, depth=2, limit=60):
        seen["ids"] = ids
        return [{"subject": "A", "relation": "REL", "key": "", "target": "B"}]

    monkeypatch.setattr(generate.retrieval, "graph_triples", fake_triples)
    client = StubClient('{"answer": "B"}')
    result = generate.answer(
        "q", retrieved={"results": [{"entry_id": "a"}], "timings": {}},
        client=client, with_triples=True,
    )
    assert seen["ids"] == ["a"]
    assert result["answer"] == "B"


def test_generate_closed_book_skips_context():
    client = StubClient()
    result = generate.generate("Who is Paul?", mode="closed-book", client=client)
    assert result["answer"] == "An answer (Arrakis)"
    assert result["citations"] == []
    prompt = client.calls[0]["messages"][-1]["content"]
    assert "Context:" not in prompt


def test_generate_rag_without_context_does_not_call_the_llm():
    client = StubClient()
    result = generate.generate("Who is Paul?", chunks=[], mode="rag", client=client)
    assert result["answer"] == generate.NO_CONTEXT
    assert client.calls == []


def test_generate_rag_cites_entries_in_order():
    client = StubClient()
    result = generate.generate("Who is Paul?", chunks=CHUNKS, mode="rag", client=client)
    assert result["citations"] == ["arrakis", "paul-atreides"]
    assert result["contexts"][0] == {"entry_id": "arrakis", "section": "lead", "text": "Desert planet."}
    prompt = client.calls[0]["messages"][-1]["content"]
    assert "Desert planet." in prompt and "Who is Paul?" in prompt


def test_generate_strips_think_block():
    client = StubClient("<think>long reasoning</think>\n\nSpice is on Arrakis (Arrakis).")
    result = generate.generate("Where is spice?", chunks=CHUNKS[:1], mode="rag", client=client)
    assert result["answer"] == "Spice is on Arrakis (Arrakis)."


def test_generate_retries_when_thinking_ate_the_budget():
    class ThinkClient:
        def __init__(self):
            self.calls = 0
            self.budgets = []
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        def _create(self, **kwargs):
            self.calls += 1
            self.budgets.append(kwargs.get("max_tokens"))
            content = "" if self.calls == 1 else "Quentin Butler"
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    client = ThinkClient()
    result = generate.generate("Who is the father?", chunks=CHUNKS[:1], mode="rag", client=client)
    assert result["answer"] == "Quentin Butler"
    assert client.calls == 2
    assert client.budgets == [800, 1600]


def test_generate_requests_no_thinking():
    client = StubClient('{"answer": "ok"}')
    generate.generate("q", chunks=CHUNKS[:1], mode="rag", client=client)
    assert client.calls[0]["extra_body"] == {"think": False}
    assert "no_think" not in client.calls[0]["messages"][0]["content"]


def test_generate_falls_back_when_think_is_rejected():
    class StrictClient:
        def __init__(self):
            self.calls = []
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        def _create(self, **kwargs):
            self.calls.append(kwargs)
            if "extra_body" in kwargs:
                raise TypeError("unknown field think")
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"answer": "Quentin Butler"}'))])

    client = StrictClient()
    result = generate.generate("Who is the father?", chunks=CHUNKS[:1], mode="rag", client=client)
    assert result["answer"] == "Quentin Butler"
    assert [ "extra_body" in call for call in client.calls ] == [True, False]


def test_generate_parses_json_answer():
    class JsonClient:
        def __init__(self):
            self.calls = []
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        def _create(self, **kwargs):
            self.calls.append(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"answer": "Quentin Butler (Abulurd Harkonnen)"}'))])

    client = JsonClient()
    result = generate.generate("Who is the father?", chunks=CHUNKS[:1], mode="rag", client=client)
    assert result["answer"] == "Quentin Butler (Abulurd Harkonnen)"
    assert client.calls[0]["response_format"] == {"type": "json_object"}


def test_generate_falls_back_to_plain_text():
    client = StubClient("Quentin Butler (Abulurd Harkonnen)")
    result = generate.generate("Who is the father?", chunks=CHUNKS[:1], mode="rag", client=client)
    assert result["answer"] == "Quentin Butler (Abulurd Harkonnen)"


def test_answer_merges_retrieval_and_llm_timings(monkeypatch):
    monkeypatch.setattr(generate, "chunks_for_entries", lambda ids, per_entry, query: CHUNKS[:1])
    retrieved = {"results": [{"entry_id": "arrakis"}], "timings": {"vector_s": 0.2}}
    client = StubClient()
    result = generate.answer("Who rules Arrakis?", retrieved=retrieved, client=client)
    assert result["retrieved"] == ["arrakis"]
    assert result["timings"]["vector_s"] == 0.2
    assert {"context_s", "llm_s"} <= set(result["timings"])


def test_answer_reports_unreachable_store(monkeypatch):
    def boom(ids, per_entry, query):
        raise ConnectionError("storage offline")

    monkeypatch.setattr(generate, "chunks_for_entries", boom)
    result = generate.answer("Who?", retrieved={"results": [{"entry_id": "a"}], "timings": {}})
    assert result["answer"] == generate.NO_CONTEXT
    assert "ConnectionError" in result["error"]


def test_unknown_mode_rejected():
    with pytest.raises(SystemExit):
        generate.generate("q", mode="magic")
