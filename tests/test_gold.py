import json

import pytest

from scripts import gold


def test_split_ids_handles_separators():
    assert gold._split_ids("a;b") == ["a", "b"]
    assert gold._split_ids("a,b") == ["a", "b"]
    assert gold._split_ids("") == []


def test_jaccard():
    assert gold.jaccard([], []) == 1.0
    assert gold.jaccard(["a", "b"], ["b", "c"]) == 1 / 3


def _row(verdict="keep", answer="Paul Atreides", entries="paul-atreides", hops=1):
    return {"verdict": verdict, "gold_answer": answer, "gold_entry_ids": entries, "hops": hops}


def test_agreement_flags_hop_mismatch():
    metrics = gold.agreement(_row(hops=1), _row(hops=2))
    assert metrics["answer_match"] is True
    assert metrics["entries_jaccard"] == 1.0
    assert metrics["hops_match"] is False
    assert metrics["needs_adjudication"] is True


def test_agreement_accepts_matching_rows():
    metrics = gold.agreement(_row(), _row())
    assert metrics["needs_adjudication"] is False


def test_agreement_flags_low_entry_overlap():
    metrics = gold.agreement(_row(entries="paul-atreides"), _row(entries="leto-atreides-i"))
    assert metrics["needs_adjudication"] is True


def test_agreement_flags_drop_verdict():
    metrics = gold.agreement(_row(verdict="drop"), _row())
    assert metrics["needs_adjudication"] is True


def test_kappa_bounds():
    assert gold.kappa([("keep", "keep"), ("drop", "drop")]) == 1.0
    assert gold.kappa([("keep", "drop"), ("drop", "keep")]) == -1.0
    assert gold.kappa([]) == 0.0


def test_csv_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(gold.config, "GOLD", tmp_path)
    gold.write_csv("t.csv", [{"a": "1", "b": "x;y"}], ["a", "b"])
    assert gold.read_csv("t.csv") == [{"a": "1", "b": "x;y"}]


def test_normalize_annotation_clamps_bad_values():
    result = gold._normalize_annotation(
        "q1",
        {"verdict": "weird", "hops": "9", "gold_entry_ids": "paul-atreides", "confidence": 5, "question": "Q"},
    )
    assert result["verdict"] == "fix"
    assert result["hops"] == 1
    assert result["gold_entry_ids"] == "paul-atreides"
    assert result["confidence"] == 1.0


def test_draft_impl_writes_candidates(tmp_path, monkeypatch):
    monkeypatch.setattr(gold.config, "GOLD", tmp_path)
    entries = [
        {"entry_id": "a", "title": "A", "facts": [{"key": "House", "value": "House H"}],
         "prose_links": [], "followed_from": [], "mentioned_in": []},
        {"entry_id": "house-h", "title": "House H", "facts": [], "prose_links": [],
         "followed_from": [], "mentioned_in": []},
    ]
    adj = gold._adjacency(entries)
    result = gold._draft_impl(
        entries, {"a": "A", "house-h": "House H"}, adj, None, False, gold.DEFAULT_PLAN
    )
    rows = gold.read_csv("candidates.csv")
    assert result["candidates"] >= 1
    assert rows[0]["qid"] == "q0001"
    assert rows[0]["seed_entry_ids"] == "a;house-h"


def _annotation(qid, verdict="keep", answer="A", entries="a", hops=1):
    return {
        "qid": qid, "verdict": verdict, "question": f"Q {qid}", "hops": hops, "type": "fact",
        "gold_answer": answer, "gold_entry_ids": entries, "confidence": 0.9, "notes": "",
    }


def test_merge_and_finalize_take_agreed_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(gold.config, "GOLD", tmp_path)
    keep_entries = [
        {"entry_id": eid, "title": eid.upper(), "facts": [], "prose_links": [],
         "followed_from": [], "mentioned_in": []}
        for eid in ("a", "b", "c")
    ]
    monkeypatch.setattr(gold, "load_entries", lambda limit=None: keep_entries)
    candidates = [
        {"qid": "q0001", "question": "Q1", "hops": "1", "type": "fact",
         "seed_entry_ids": "a;b", "seed_evidence": "e"},
        {"qid": "q0002", "question": "Q2", "hops": "2", "type": "path",
         "seed_entry_ids": "a;c", "seed_evidence": "e2"},
    ]
    gold.write_csv("candidates.csv", candidates, gold.CANDIDATE_FIELDS)
    gold.write_csv(
        "annotation_a.csv",
        [_annotation("q0001"), _annotation("q0002", answer="A", entries="a", hops=2)],
        gold.ANNOTATION_FIELDS,
    )
    gold.write_csv(
        "annotation_b.csv",
        [_annotation("q0001"), _annotation("q0002", answer="C", entries="c", hops=3)],
        gold.ANNOTATION_FIELDS,
    )
    merged = gold.merge()
    assert merged["rows"] == 2 and merged["needs_adjudication"] == 1
    result = gold.finalize()
    queries = gold.read_csv("queries.csv")
    assert result["queries"] == 1
    assert queries[0]["qid"] == "q0001" and queries[0]["source"] == "agreed"


def test_parse_plan_accepts_four_buckets():
    assert gold.parse_plan("36,36,24,13") == (36, 36, 24, 13)


def test_seed_order_round_robins_categories():
    entries = [
        {"entry_id": "a", "categories": ["Characters"]},
        {"entry_id": "b", "categories": ["Characters"]},
        {"entry_id": "c", "categories": ["Planets"]},
    ]
    adj = {"a": [], "b": [], "c": []}
    assert gold._seed_order(entries, adj) == ["a", "c", "b"]


def test_fanout_candidates_make_list_and_aggregation():
    adj = {
        "paul": [{"label": "MEMBER_OF_HOUSE", "target": "atreides"}],
        "leto": [{"label": "MEMBER_OF_HOUSE", "target": "atreides"}],
        "jessica": [{"label": "MEMBER_OF_HOUSE", "target": "atreides"}],
    }
    titles = {"atreides": "House Atreides", "paul": "Paul", "leto": "Leto", "jessica": "Jessica"}
    rows = gold._fanout_candidates(adj, titles, 10)
    kinds = {row["type"] for row in rows}
    assert kinds == {"list", "aggregation"}
    assert all("atreides" in row["seed_entry_ids"].split(";") for row in rows)


def test_mix_report_flags_off_target_buckets():
    rows = [{"hops": "1", "type": "fact"}] * 33 + [{"hops": "2", "type": "path"}] * 33
    rows += [{"hops": "3", "type": "path"}] * 22 + [{"hops": "1", "type": "list"}] * 12
    report = gold.mix_report(rows)
    assert report["total_ok"] is True and report["within_tolerance"] is True
    assert report["counts"]["list"] == 12
    assert gold.mix_report(rows[:10])["total_ok"] is False



SHEET_ENTRY = {"entry_id": "a", "title": "A", "facts": [{"key": "House", "value": "H"}]}


def test_sheet_context_lists_slugs_and_caps():
    by_id = {"a": SHEET_ENTRY, "b": {**SHEET_ENTRY, "entry_id": "b", "title": "B"}}
    text = gold._sheet_context(["a", "b", "missing"], by_id)
    assert "A (a): House: H" in text and "B (b): House: H" in text
    assert len(gold._sheet_context(["a"], by_id, max_chars=5)) <= 5


def test_sheets_write_blank_annotation_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(gold.config, "GOLD", tmp_path)
    monkeypatch.setattr(gold, "load_entries", lambda limit=None: [SHEET_ENTRY])
    gold.write_csv(
        "candidates.csv",
        [{"qid": "q0001", "question": "Q", "hops": "1", "type": "fact",
          "seed_entry_ids": "a", "seed_evidence": "E"}],
        gold.CANDIDATE_FIELDS,
    )
    result = gold.sheets()
    assert result["rows"] == 1
    for name in ("annotation_a.csv", "annotation_b.csv"):
        rows = gold.read_csv(name)
        assert rows[0]["qid"] == "q0001"
        assert rows[0]["draft_question"] == "Q" and rows[0]["question"] == "Q"
        assert rows[0]["verdict"] == "" and rows[0]["gold_answer"] == ""
        assert "A (a)" in rows[0]["context"]


def test_sheets_refuse_to_overwrite_annotations(tmp_path, monkeypatch):
    monkeypatch.setattr(gold.config, "GOLD", tmp_path)
    monkeypatch.setattr(gold, "load_entries", lambda limit=None: [SHEET_ENTRY])
    gold.write_csv(
        "candidates.csv",
        [{"qid": "q0001", "question": "Q", "hops": "1", "type": "fact",
          "seed_entry_ids": "a", "seed_evidence": "E"}],
        gold.CANDIDATE_FIELDS,
    )
    gold.sheets()
    rows = gold.read_csv("annotation_a.csv")
    rows[0]["verdict"] = "keep"
    gold.write_csv("annotation_a.csv", rows, gold.SHEET_FIELDS)
    with pytest.raises(SystemExit):
        gold.sheets()
    assert gold.sheets(force=True)["rows"] == 1


def test_check_sheets_flags_blank_and_unknown(tmp_path, monkeypatch):
    monkeypatch.setattr(gold.config, "GOLD", tmp_path)
    monkeypatch.setattr(gold, "load_entries", lambda limit=None: [SHEET_ENTRY])
    gold.write_csv(
        "annotation_a.csv",
        [{"qid": "q0001", "verdict": "", "gold_answer": "", "gold_entry_ids": "ghost"}],
        gold.SHEET_FIELDS,
    )
    gold.write_csv(
        "annotation_b.csv",
        [{"qid": "q0001", "verdict": "keep", "gold_answer": "A", "gold_entry_ids": "a"}],
        gold.SHEET_FIELDS,
    )
    report = gold.check_sheets()
    assert report["annotators"]["a"]["blank_verdict"] == 1
    assert ("ghost", 1) in report["annotators"]["a"]["unknown_entry_ids"]
    assert report["annotators"]["b"]["blank_verdict"] == 0
    assert report["duplicate_qids"] == []


ADJ_ROW = {
    "qid": "q0001", "question": "Q", "hops": "1", "type": "fact", "seed_entry_ids": "a",
    "a_verdict": "keep", "a_question": "Q", "a_hops": "1", "a_answer": "A", "a_entry_ids": "a",
    "a_confidence": "0.9", "b_verdict": "drop", "b_question": "", "b_hops": "", "b_answer": "",
    "b_entry_ids": "", "b_confidence": "0.2", "answer_match": "false", "entries_jaccard": "0",
    "hops_match": "true", "needs_adjudication": "true",
}


def _seed_adjudication(tmp_path, monkeypatch, rows=None):
    monkeypatch.setattr(gold.config, "GOLD", tmp_path)
    monkeypatch.setattr(gold, "load_entries", lambda limit=None: [SHEET_ENTRY])
    gold.write_csv(
        "candidates.csv",
        [{"qid": "q0001", "question": "Q", "hops": "1", "type": "fact",
          "seed_entry_ids": "a", "seed_evidence": "A -[X]-> B"}],
        gold.CANDIDATE_FIELDS,
    )
    gold.write_csv("adjudication.csv", rows if rows is not None else [ADJ_ROW], gold.ADJUDICATION_FIELDS)


def test_adjudicate_sheet_prefills_disagreements_only(tmp_path, monkeypatch):
    agreed = {**ADJ_ROW, "qid": "q0002", "needs_adjudication": "false"}
    _seed_adjudication(tmp_path, monkeypatch, [ADJ_ROW, agreed])
    result = gold.adjudicate_sheet()
    assert result["rows"] == 1
    rows = gold.read_csv("decisions.csv")
    assert [r["qid"] for r in rows] == ["q0001"]
    assert rows[0]["a_answer"] == "A" and rows[0]["b_verdict"] == "drop"
    assert "A (a)" in rows[0]["context"] and rows[0]["seed_evidence"] == "A -[X]-> B"
    assert rows[0]["verdict"] == "" and rows[0]["gold_answer"] == ""
    assert gold.adjudicate_sheet(all_rows=True)["rows"] == 2


def test_adjudicate_sheet_refuses_to_overwrite_decisions(tmp_path, monkeypatch):
    _seed_adjudication(tmp_path, monkeypatch)
    gold.adjudicate_sheet()
    rows = gold.read_csv("decisions.csv")
    rows[0]["verdict"] = "keep"
    gold.write_csv("decisions.csv", rows, gold.ADJUDICATION_SHEET_FIELDS)
    with pytest.raises(SystemExit):
        gold.adjudicate_sheet()
    assert gold.adjudicate_sheet(force=True)["rows"] == 1


def test_check_sheets_validates_decisions(tmp_path, monkeypatch):
    _seed_adjudication(tmp_path, monkeypatch)
    gold.write_csv(
        "decisions.csv",
        [
            {"qid": "q0001", "verdict": "", "gold_answer": "", "gold_entry_ids": "ghost"},
            {"qid": "q9999", "verdict": "keep", "gold_answer": "A", "gold_entry_ids": "a"},
        ],
        gold.ADJUDICATION_SHEET_FIELDS,
    )
    report = gold.check_sheets()["decisions"]
    assert report["rows"] == 2
    assert report["blank_verdict"] == 1
    assert ("ghost", 1) in report["unknown_entry_ids"]
    assert report["not_in_adjudication"] == ["q9999"]
    assert report["undecided_disagreements"] == ["q0001"]


def _extraction_sheet(rows):
    return "\n".join(",".join(str(v) for v in r) for r in rows) + "\n"


def test_score_extraction_counts_entity_only_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(gold.config, "GOLD", tmp_path)
    monkeypatch.setattr(gold.config, "LLM_CACHE", tmp_path / "llm")
    monkeypatch.setattr(gold.config, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(gold, "load_entries", lambda limit=None: [
        {"entry_id": "a", "title": "A", "facts": [], "prose_links": [],
         "followed_from": [], "mentioned_in": []},
    ])
    (tmp_path / "extraction").mkdir()
    (tmp_path / "extraction" / "gold.csv").write_text(
        "entry_id,kind,subject,relation,object,evidence,notes\n"
        "a,entity,Lankiveil,,,\n"
        "a,entity,Caladan,,,\n",
        encoding="utf-8",
    )
    (tmp_path / "llm").mkdir()
    (tmp_path / "llm" / "a.json").write_text(json.dumps({
        "entry_id": "a", "model": "m1",
        "relations": [
            {"subject": "Lankiveil", "relation": "LOCATED_IN", "object": "a"},
        ],
    }), encoding="utf-8")

    result = gold.score_extraction()
    assert result["entries"] == 1
    assert result["entities"]["gold"] == 2
    assert result["entities"]["pred"] == 2
    assert result["entities"]["tp"] == 1
    assert result["entities"]["recall"] == 0.5
    assert result["relations"]["gold"] == 0


def test_score_extraction_precision_recall(tmp_path, monkeypatch):
    from scripts import config as cfg

    monkeypatch.setattr(gold.config, "GOLD", tmp_path)
    monkeypatch.setattr(gold.config, "LLM_CACHE", tmp_path / "llm")
    monkeypatch.setattr(gold.config, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(gold, "load_entries", lambda limit=None: [
        {"entry_id": "a", "title": "A", "facts": [], "prose_links": [],
         "followed_from": [], "mentioned_in": []},
    ])
    (tmp_path / "extraction").mkdir()
    (tmp_path / "extraction" / "gold.csv").write_text(
        "entry_id,kind,subject,relation,object,evidence,notes\n"
        "a,relation,Abulurd Harkonnen,HAS_FATHER,Quentin Butler,,\n"
        "a,relation,Abulurd Harkonnen,HAS_MENTOR,Vorian Atreides,,\n"
        "a,entity,Lankiveil,,,\n",
        encoding="utf-8",
    )
    (tmp_path / "llm").mkdir()
    (tmp_path / "llm" / "a.json").write_text(json.dumps({
        "entry_id": "a", "model": "m1",
        "relations": [
            {"subject": "Abulurd Harkonnen", "relation": "HAS_FATHER", "object": "Quentin Butler"},
            {"subject": "Abulurd", "relation": "HAS_FATHER", "object": "Quentin Butler"},
        ],
    }), encoding="utf-8")

    check = gold.check_extraction()
    assert check["ok"] is True and check["filled_rows"] == 3

    result = gold.score_extraction()
    # relations: gold 2, pred 2, one exact triple matches -> P=R=F1=0.5
    assert result["relations"]["tp"] == 1
    assert result["relations"]["precision"] == 0.5
    assert result["relations"]["recall"] == 0.5
    # entities: gold {abulurd harkonnen, quentin butler, vorian atreides, lankiveil}
    assert result["entities"]["gold"] == 4
    assert result["models"] == {"m1": 1}


def test_check_extraction_flags_bad_relations(tmp_path, monkeypatch):
    monkeypatch.setattr(gold.config, "GOLD", tmp_path)
    monkeypatch.setattr(gold, "load_entries", lambda limit=None: [
        {"entry_id": "a", "title": "A", "facts": [], "prose_links": [],
         "followed_from": [], "mentioned_in": []},
    ])
    (tmp_path / "extraction").mkdir()
    (tmp_path / "extraction" / "gold.csv").write_text(
        "entry_id,kind,subject,relation,object,evidence,notes\n"
        "a,relation,X,BEST_FRIENDS,Y,,\n"
        "a,relation,X,HAS_FATHER,Y,,\n"
        "a,relation,X,HAS_FATHER,Y,,\n",
        encoding="utf-8",
    )
    check = gold.check_extraction()
    assert check["ok"] is False
    assert "relation not in enum: BEST_FRIENDS" in check["problems"]
    assert check["problems"]["duplicate triple"] == 1


def test_extract_sheets_all_entries_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(gold.config, "GOLD", tmp_path)
    monkeypatch.setattr(gold, "load_entries", lambda limit=None: [
        {"entry_id": f"e{i}", "title": f"E{i}", "facts": [], "prose_links": [],
         "followed_from": [], "mentioned_in": []} for i in range(5)
    ])
    result = gold.extract_sheets()
    rows = gold.read_csv("extraction/gold.csv")
    assert result["entries"] == 5 and rows[0]["entry_id"] == "e0"
    with pytest.raises(SystemExit):
        gold.extract_sheets()
    forced = gold.extract_sheets(limit=2, force=True)
    assert forced["entries"] == 2
