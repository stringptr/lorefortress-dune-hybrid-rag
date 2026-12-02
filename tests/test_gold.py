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

