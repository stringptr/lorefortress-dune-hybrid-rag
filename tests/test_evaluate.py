import json
from types import SimpleNamespace

import pytest

from scripts import evaluate


def test_normalize_answer_drops_articles_and_punctuation():
    assert evaluate.normalize_answer("The Spice, of Arrakis!") == "spice of arrakis"


def test_strip_citation_keeps_inner_parentheses():
    assert evaluate.strip_citation("Quentin Butler (Abulurd Harkonnen)") == "Quentin Butler"
    assert evaluate.strip_citation("Yes (for addicts), water kills") == "Yes (for addicts), water kills"
    assert evaluate.strip_citation("") == ""


def test_exact_match_and_token_f1():
    assert evaluate.exact_match("The Spice", "spice") == 1.0
    assert evaluate.exact_match("Arrakis", "Caladan") == 0.0
    assert evaluate.token_f1("spice of arrakis", "spice arrakis") == 0.8
    assert evaluate.token_f1("", "") == 1.0
    assert evaluate.token_f1("x", "") == 0.0


def test_retrieval_scores_rank_and_overlap():
    scores = evaluate.retrieval_scores(["a", "b", "c"], ["b", "c"], ks=(1, 3))
    assert scores["mrr"] == 0.5
    assert scores["hit@1"] == 0.0
    assert scores["hit@3"] == 1.0
    assert scores["mrr@1"] == 0.0
    assert scores["mrr@3"] == 0.5
    assert scores["recall@1"] == 0.0
    assert scores["recall@3"] == 1.0
    assert scores["precision@3"] == round(2 / 3, 4)


def test_retrieval_scores_gold_beyond_k_gives_zero_mrr_at_k():
    scores = evaluate.retrieval_scores(["a", "b", "x"], ["x"], ks=(1, 2, 3))
    assert scores["mrr"] == round(1 / 3, 4)
    assert scores["mrr@1"] == 0.0 and scores["mrr@2"] == 0.0
    assert scores["mrr@3"] == round(1 / 3, 4)
    assert scores["hit@2"] == 0.0 and scores["hit@3"] == 1.0


def test_retrieval_scores_without_gold():
    scores = evaluate.retrieval_scores(["a"], [], ks=(1,))
    assert scores["mrr"] == 0.0
    assert scores["recall@1"] == 0.0


def test_summarize_and_by_hops():
    rows = [
        {"hops": "1", "recall@3": 1.0, "precision@3": 0.5, "mrr": 1.0, "mrr@3": 1.0, "hit@3": 1.0},
        {"hops": "2", "recall@3": 0.0, "precision@3": 0.0, "mrr": 0.0, "mrr@3": 0.0, "hit@3": 0.0},
    ]
    summary = evaluate.summarize(rows, ks=(3,))
    assert summary["queries"] == 2
    assert summary["recall@3"] == 0.5
    assert summary["mrr@3"] == 0.5
    assert summary["hit@3"] == 0.5
    grouped = evaluate.by_hops(rows, ks=(3,))
    assert grouped["1"]["mrr"] == 1.0 and grouped["2"]["mrr"] == 0.0


def test_judge_must_differ_from_generator(monkeypatch):
    monkeypatch.setattr(evaluate.config, "GENERATE_MODEL", "gen-model")
    monkeypatch.setattr(evaluate.config, "RAGAS_JUDGE_MODEL", "gen-model")
    with pytest.raises(SystemExit):
        evaluate.judge_answer("q", "gold", "pred")


class StubClient:
    def __init__(self, content: str):
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self._content = content

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self._content))])


def test_judge_parses_json(monkeypatch):
    monkeypatch.setattr(evaluate.config, "RAGAS_JUDGE_MODEL", "judge-model")
    client = StubClient('{"correct": true, "reason": "same person"}')
    verdict = evaluate.judge_answer("Who?", "Muad'Dib", "Usul", client=client)
    assert verdict == {"correct": True, "reason": "same person"}
    assert len(client.calls) == 1


def test_gold_contained_accepts_qualifiers_not_partials():
    assert evaluate.gold_contained("Canopus system", "Canopus") is True
    assert evaluate.gold_contained("St. Alia of the Knife",
                                   "Saint Alia of the Knife; Regent of the Atreides Empire") is False
    assert evaluate.gold_contained("something else", "") is False


def test_gold_contained_is_order_sensitive():
    assert evaluate.gold_contained("His mentor was Vorian Atreides", "Vorian Atreides") is True
    assert evaluate.gold_contained("Atreides Vorian was his mentor", "Vorian Atreides") is False


def test_judge_auto_accepts_contained_gold_without_llm(monkeypatch):
    monkeypatch.setattr(evaluate.config, "RAGAS_JUDGE_MODEL", "judge-model")
    client = StubClient('{"correct": false}')
    verdict = evaluate.judge_answer("In which system is Arrakis?", "Canopus", "Canopus system", client=client)
    assert verdict["correct"] is True
    assert client.calls == []


def test_evaluate_writes_jsonl_and_summary(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluate.config, "GOLD", tmp_path)
    monkeypatch.setattr(evaluate.config, "RESULTS", tmp_path / "results")
    (tmp_path / "queries.csv").write_text(
        "qid,question,hops,type,gold_answer,gold_entry_ids,source\n"
        "q1,Who rules Arrakis?,1,fact,Paul Atreides,paul-atreides;arrakis,agreed\n"
        "q2,Who is Leto?,2,path,Leto Atreides,leto-atreides,agreed\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(evaluate, "load_entries", lambda: [])

    def fake_retrieve(text, **kwargs):
        ids = ["paul-atreides", "arrakis"] if "Arrakis" in text else ["leto-atreides"]
        return {"results": [{"entry_id": i} for i in ids], "timings": {"vector_s": 0.1}}

    monkeypatch.setattr(evaluate.retrieval, "retrieve", fake_retrieve)
    result = evaluate.evaluate(method="vector", ks=(3,), output="t.jsonl")

    assert result["queries"] == 2
    assert result["summary"]["recall@3"] == 1.0
    rows = (tmp_path / "results" / "t.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(rows) == 2 and '"qid": "q1"' in rows[0]
    summary = (tmp_path / "results" / "t.summary.json").read_text(encoding="utf-8")
    assert '"by_hops"' in summary


def test_evaluate_requires_gold_file(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluate.config, "GOLD", tmp_path)
    with pytest.raises(SystemExit):
        evaluate.evaluate()


def test_evaluate_closed_book_skips_retrieval_and_always_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluate.config, "GOLD", tmp_path)
    monkeypatch.setattr(evaluate.config, "RESULTS", tmp_path / "results")
    (tmp_path / "queries.csv").write_text(
        "qid,question,hops,type,gold_answer,gold_entry_ids,source\n"
        "q1,Who rules Arrakis?,1,fact,Paul Atreides,paul-atreides,agreed\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(evaluate, "load_entries", lambda: [])

    def boom(*args, **kwargs):
        raise AssertionError("closed-book must not retrieve")

    monkeypatch.setattr(evaluate.retrieval, "retrieve", boom)
    calls = []

    def fake_answer(text, **kwargs):
        calls.append(kwargs["mode"])
        return {"answer": "Paul Atreides", "citations": [], "contexts": [], "timings": {"llm_s": 0.2}}

    monkeypatch.setattr(evaluate.generate, "answer", fake_answer)
    result = evaluate.evaluate(method="hybrid", mode="closed-book", output="cb.jsonl")

    assert result["queries"] == 1 and calls == ["closed-book"]  # --generate implied
    row = json.loads((tmp_path / "results" / "cb.jsonl").read_text(encoding="utf-8"))
    assert row["em"] == 1.0 and "retrieved" not in row and row["context_texts"] == []
    assert result["summary"]["mode"] == "closed-book"
    assert result["summary"]["em"] == 1.0 and result["summary"]["mrr@3"] == 0.0


def test_compare_results_reads_summaries(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluate.config, "RESULTS", tmp_path)
    (tmp_path / "bm25.summary.json").write_text(
        '{"method": "bm25", "queries": 2, "recall@3": 0.5, "mrr@3": 0.75, "hit@10": 1.0}',
        encoding="utf-8",
    )
    (tmp_path / "bench_traverse.json").write_text("{}", encoding="utf-8")
    (tmp_path / "extraction.summary.json").write_text(
        '{"entries": 5, "relations": {"precision": 0.4}}', encoding="utf-8"
    )
    rows = evaluate.compare_results()
    assert len(rows) == 1
    assert rows[0]["file"] == "bm25.summary.json"
    assert rows[0]["mrr@3"] == 0.75
    assert rows[0]["hit@10"] == 1.0


def test_ragas_load_rows_and_build_samples(tmp_path):
    from ragas.dataset_schema import EvaluationDataset

    from scripts import ragas_eval

    path = tmp_path / "r.jsonl"
    good = {
        "question": "Who?", "answer": "Paul", "gold_answer": "Paul Atreides",
        "context_texts": ["c1", "c2"],
    }
    path.write_text(
        json.dumps(good) + "\n"
        + json.dumps({"question": "x", "answer": "", "context_texts": []}) + "\n",
        encoding="utf-8",
    )
    rows = ragas_eval.load_rows(str(path))
    assert rows == [good]
    dataset = EvaluationDataset(samples=ragas_eval.build_samples(rows))
    assert len(dataset) == 1
    sample = dataset[0]
    assert sample.user_input == "Who?" and sample.retrieved_contexts == ["c1", "c2"]


def test_ragas_gate_uses_generate_model(monkeypatch):
    from scripts import ragas_eval

    monkeypatch.setattr(ragas_eval.config, "RAGAS_JUDGE_MODEL", "judge-model")
    monkeypatch.setattr(ragas_eval.config, "GENERATE_MODEL", "judge-model")
    with pytest.raises(SystemExit):
        ragas_eval.run_ragas("results/whatever.jsonl")


def test_ragas_scores_fail_loudly_when_a_metric_is_missing():
    import pandas as pd

    from scripts import ragas_eval

    partial = pd.DataFrame([{"faithfulness": 0.5, "answer_relevancy": 0.75}])
    with pytest.raises(SystemExit, match="context_precision"):
        ragas_eval._scores(partial)
    full = pd.DataFrame([
        {"faithfulness": 0.5, "answer_relevancy": 0.5, "context_precision": 1.0, "context_recall": 0.0},
        {"faithfulness": 1.0, "answer_relevancy": 0.5, "context_precision": 1.0, "context_recall": 0.0},
    ])
    scores = ragas_eval._scores(full)
    assert scores["faithfulness"] == 0.75
    assert len(scores) == 4


def test_ragas_metric_counts_expose_failed_cells():
    import math

    import pandas as pd

    from scripts import ragas_eval

    nan = float("nan")
    frame = pd.DataFrame([
        {"faithfulness": 0.5, "answer_relevancy": nan, "context_precision": 1.0, "context_recall": 0.0},
        {"faithfulness": nan, "answer_relevancy": nan, "context_precision": 1.0, "context_recall": 0.0},
    ])
    counts = ragas_eval._metric_counts(frame)
    assert counts == {
        "faithfulness": 1, "answer_relevancy": 0, "context_precision": 2, "context_recall": 2
    }
    # a mean over the surviving cells must not be mistaken for a full-corpus score
    assert not math.isnan(ragas_eval._scores(frame)["context_recall"])
