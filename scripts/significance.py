"""Bootstrap confidence intervals and paired Wilcoxon tests over evaluate results.

Reads the per-query jsonl files written by `hybridrag evaluate` and reports, for every
retrieval method and every retrieval metric, the mean with a 95% bootstrap interval,
plus pairwise paired tests (Wilcoxon signed-rank, Holm-corrected) with rank-biserial
effect size. Same queries, same resamples: differences are paired by qid.
"""

from __future__ import annotations

import argparse
import json
import math
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy.stats import rankdata, wilcoxon

from . import config

DEFAULT_METRICS = (
    "recall@3",
    "recall@5",
    "recall@10",
    "mrr@3",
    "mrr@5",
    "mrr@10",
)
DEFAULT_METHODS = ("vector", "bm25", "graph", "hybrid")
SCOPES = ("all", "hop1", "hop2", "hop3")
ITALPHA = 0.05


def load_run(path: Path) -> dict[str, dict]:
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return {row["qid"]: row for row in rows}


def scope_rows(run: dict[str, dict], scope: str) -> dict[str, dict]:
    if scope == "all":
        return run
    hop = scope[-1]
    return {qid: row for qid, row in run.items() if str(row.get("hops", "")).strip() == hop}


def paired_ids(runs: dict[str, dict[str, dict]]) -> list[str]:
    shared = set.intersection(*(set(run) for run in runs.values()))
    return sorted(shared)


def bootstrap_mean(values: np.ndarray, iterations: int, rng: np.random.Generator) -> tuple[float, float, float]:
    n = len(values)
    draws = rng.integers(0, n, size=(iterations, n))
    means = values[draws].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return float(values.mean()), float(lo), float(hi)


def boot_delta(a: np.ndarray, b: np.ndarray, iterations: int, rng: np.random.Generator) -> tuple[float, float, float]:
    n = len(a)
    draws = rng.integers(0, n, size=(iterations, n))
    deltas = (a[draws] - b[draws]).mean(axis=1)
    lo, hi = np.percentile(deltas, [2.5, 97.5])
    return float(a.mean() - b.mean()), float(lo), float(hi)


def rank_biserial(a: np.ndarray, b: np.ndarray) -> tuple[float, float, int]:
    diff = a - b
    nonzero = diff[diff != 0]
    if not len(nonzero):
        return 1.0, 0.0, 0
    ranks = rankdata(np.abs(nonzero))
    w_pos = float(ranks[nonzero > 0].sum())
    w_neg = float(ranks[nonzero < 0].sum())
    total = w_pos + w_neg
    effect = (w_pos - w_neg) / total if total else 0.0
    p = float(wilcoxon(a, b, zero_method="wilcox", alternative="two-sided").pvalue)
    return p, float(effect), int(len(nonzero))


def holm(pvalues: list[float]) -> list[float]:
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adjusted = [0.0] * len(pvalues)
    running = 0.0
    m = len(pvalues)
    for rank, idx in enumerate(order):
        value = min(1.0, (m - rank) * pvalues[idx])
        running = max(running, value)
        adjusted[idx] = running
    return adjusted


def analyze(
    runs: dict[str, dict[str, dict]],
    metrics: tuple[str, ...] = DEFAULT_METRICS,
    iterations: int = 10_000,
    seed: int = 42,
    alpha: float = ITALPHA,
) -> dict:
    rng = np.random.default_rng(seed)
    methods = list(runs)
    payload: dict = {
        "meta": {
            "queries": len(paired_ids(runs)),
            "methods": methods,
            "metrics": list(metrics),
            "bootstrap_iterations": iterations,
            "bootstrap": "percentile, paired by qid",
            "test": "Wilcoxon signed-rank, two-sided, zeros discarded, Holm across method pairs",
            "alpha": alpha,
            "seed": seed,
        },
        "methods": {},
        "pairs": [],
    }

    for scope in SCOPES:
        scoped = {method: scope_rows(run, scope) for method, run in runs.items()}
        qids = paired_ids(scoped)
        if not qids:
            continue
        payload["methods"][scope] = {}
        for method in methods:
            payload["methods"][scope][method] = {}
            for metric in metrics:
                values = np.array([float(scoped[method][qid].get(metric, 0.0)) for qid in qids])
                mean, lo, hi = bootstrap_mean(values, iterations, rng)
                payload["methods"][scope][method][metric] = {
                    "mean": round(mean, 4),
                    "ci_low": round(lo, 4),
                    "ci_high": round(hi, 4),
                    "n": len(values),
                }

        for metric in metrics:
            vectors = {
                method: np.array([float(scoped[method][qid].get(metric, 0.0)) for qid in qids])
                for method in methods
            }
            group: list[dict] = []
            for a_name, b_name in combinations(methods, 2):
                a, b = vectors[a_name], vectors[b_name]
                delta, lo, hi = boot_delta(a, b, iterations, rng)
                p, effect, n_nonzero = rank_biserial(a, b)
                group.append({
                    "method_a": a_name,
                    "method_b": b_name,
                    "scope": scope,
                    "metric": metric,
                    "n": len(a),
                    "n_nonzero": n_nonzero,
                    "mean_a": round(float(a.mean()), 4),
                    "mean_b": round(float(b.mean()), 4),
                    "delta": round(delta, 4),
                    "delta_ci_low": round(lo, 4),
                    "delta_ci_high": round(hi, 4),
                    "p_raw": float(f"{p:.4g}"),
                    "effect_rank_biserial": round(effect, 4),
                })
            for record, p_adj in zip(group, holm([rec["p_raw"] for rec in group])):
                record["p_holm"] = float(f"{p_adj:.4g}")
                record["significant"] = bool(p_adj < alpha)
            payload["pairs"].extend(group)

    return payload


def to_markdown(payload: dict, metrics: tuple[str, ...]) -> str:
    lines = ["# Significance report", ""]
    meta = payload["meta"]
    lines.append(
        f"{meta['queries']} paired queries, {meta['bootstrap_iterations']} bootstrap resamples "
        f"(seed {meta['seed']}), Wilcoxon signed-rank with Holm correction across method pairs."
    )
    lines.append("")
    methods = meta["methods"]
    header = "| Method | " + " | ".join(metrics) + " |"

    for scope in ("all", "hop1", "hop2", "hop3"):
        if scope not in payload["methods"]:
            continue
        lines.append("")
        lines.append(f"## Scope: {scope}")
        lines.append("")
        lines.append(header)
        lines.append("|---" * (len(metrics) + 1) + "|")
        for method in methods:
            cells = []
            for metric in metrics:
                cell = payload["methods"][scope][method][metric]
                cells.append(f"{cell['mean']:.3f} [{cell['ci_low']:.3f}, {cell['ci_high']:.3f}]")
            lines.append(f"| {method} | " + " | ".join(cells) + " |")

    lines.append("")
    lines.append("## Pairwise differences (all queries)")
    lines.append("")
    lines.append("| Comparison | Metric | Delta | 95% CI | p (Holm) | effect r |")
    lines.append("|---|---|---|---|---|---|")
    for record in payload["pairs"]:
        if record["scope"] != "all":
            continue
        marker = "*" if record["significant"] else ""
        lines.append(
            f"| {record['method_a']} vs {record['method_b']} | {record['metric']} | "
            f"{record['delta']:+.3f} | [{record['delta_ci_low']:+.3f}, {record['delta_ci_high']:+.3f}] | "
            f"{record['p_holm']:.3g}{marker} | {record['effect_rank_biserial']:+.2f} |"
        )
    lines.append("")
    lines.append("* marks Holm-adjusted p < 0.05.")
    lines.append("")
    return "\n".join(lines)


def run(
    results_dir: Path | None = None,
    methods: tuple[str, ...] = DEFAULT_METHODS,
    metrics: tuple[str, ...] = DEFAULT_METRICS,
    iterations: int = 10_000,
    seed: int = 42,
    output: Path | None = None,
    quiet: bool = False,
) -> dict:
    results_dir = Path(results_dir) if results_dir else config.RESULTS
    runs: dict[str, dict[str, dict]] = {}
    for method in methods:
        path = results_dir / f"{method}.jsonl"
        if not path.exists():
            if not quiet:
                print(f"significance: skipping {method}, no {path}")
            continue
        runs[method] = load_run(path)
    if len(runs) < 2:
        raise SystemExit("significance: need at least two results/<method>.jsonl files")

    payload = analyze(runs, metrics=metrics, iterations=iterations, seed=seed)
    output = output or results_dir / "significance.json"
    output.write_text(json.dumps(payload, indent=2) + "\n")
    markdown_path = output.with_suffix(".md")
    markdown_path.write_text(to_markdown(payload, metrics))
    if not quiet:
        print(f"significance: wrote {output} and {markdown_path}")
    return payload


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="bootstrap CI + paired Wilcoxon over evaluate results")
    parser.add_argument("--results", type=Path, default=None, help="results directory")
    parser.add_argument("--methods", nargs="+", default=list(DEFAULT_METHODS))
    parser.add_argument("--metrics", nargs="+", default=list(DEFAULT_METRICS))
    parser.add_argument("--bootstrap", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    run(
        results_dir=args.results,
        methods=tuple(args.methods),
        metrics=tuple(args.metrics),
        iterations=args.bootstrap,
        seed=args.seed,
        output=args.output,
    )


if __name__ == "__main__":
    main()
