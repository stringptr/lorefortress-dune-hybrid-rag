from scripts import significance


def _row(qid, hop, mrr=0.5, recall=0.5):
    return {"qid": qid, "hops": str(hop), "mrr@10": mrr, "recall@10": recall}


def test_holm_is_monotone_and_capped():
    adjusted = significance.holm([0.01, 0.02, 0.03])
    assert adjusted == [0.03, 0.04, 0.04]
    assert all(0 <= p <= 1 for p in adjusted)
    assert significance.holm([0.0]) == [0.0]


def test_rank_biserial_identical_vectors():
    import numpy as np

    a = np.array([0.5, 1.0, 0.0])
    p, effect, n_nonzero = significance.rank_biserial(a, a.copy())
    assert p == 1.0
    assert effect == 0.0
    assert n_nonzero == 0


def test_rank_biserial_is_positive_when_a_wins():
    import numpy as np

    a = np.array([1.0, 1.0, 1.0])
    b = np.array([0.0, 0.0, 0.0])
    p, effect, n_nonzero = significance.rank_biserial(a, b)
    assert effect == 1.0
    assert n_nonzero == 3
    assert 0 <= p <= 1


def test_analyze_pairs_by_qid_and_keeps_hops():
    runs = {
        "vector": {
            "q1": _row("q1", 1, mrr=0.2),
            "q2": _row("q2", 2, mrr=0.4),
            "q3": _row("q3", 3, mrr=0.6),
        },
        "hybrid": {
            "q1": _row("q1", 1, mrr=0.4),
            "q2": _row("q2", 2, mrr=0.6),
            "q3": _row("q3", 3, mrr=0.8),
        },
    }
    payload = significance.analyze(runs, metrics=("mrr@10",), iterations=200)
    assert payload["meta"]["queries"] == 3
    assert payload["methods"]["all"]["hybrid"]["mrr@10"]["mean"] == 0.6
    assert payload["methods"]["hop2"]["vector"]["mrr@10"]["mean"] == 0.4
    pair = next(p for p in payload["pairs"] if p["scope"] == "all")
    assert pair["method_a"] == "vector"
    assert pair["delta"] == -0.2
    assert pair["n"] == 3
    assert pair["effect_rank_biserial"] == -1.0


def test_analyze_ignores_unpaired_queries():
    runs = {
        "a": {"q1": _row("q1", 1), "q2": _row("q2", 1)},
        "b": {"q1": _row("q1", 1, mrr=0.9), "q3": _row("q3", 1)},
    }
    payload = significance.analyze(runs, metrics=("mrr@10",), iterations=100)
    assert payload["meta"]["queries"] == 1
    assert payload["methods"]["all"]["a"]["mrr@10"]["n"] == 1
