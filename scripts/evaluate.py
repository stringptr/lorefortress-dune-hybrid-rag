"""Retrieval and answer evaluation against the gold query set (E1, E2, E9)."""

from __future__ import annotations

import csv
import json
import math
import re
import time
from collections import Counter
from pathlib import Path

from openai import OpenAI

from . import config, generate, progress, retrieval
from .parse import load_entries

PUNCT_RE = re.compile(r"[^a-z0-9\s]")
SPACE_RE = re.compile(r"\s+")
ARTICLES = {"a", "an", "the"}
DEFAULT_KS = (3, 5, 10)
CITATION_RE = re.compile(r"\s*\([^()]*\)\s*$")

JUDGE_SYSTEM = """You grade one answer to a Dune lore question.
Return JSON only: {"correct": true|false, "reason": str}.
Mark correct only when the predicted answer conveys the gold answer. The gold answer may be a
terse phrase while the prediction is a full sentence; judge the content, not the length or style.
- A paraphrase of the gold answer is correct.
- A correct answer with a minor qualifier ("Canopus system" for "Canopus") is correct.
- An answer covering only part of a multi-part gold answer ("St. Alia of the Knife" when gold
  also names a second title) is incorrect.
- A different entity or a contradiction is incorrect.
Ignore wording, aliases, extra detail, and a trailing parenthetical citation such as "(Arrakis)".
Mark incorrect when it contradicts the gold answer or says it does not know."""


def read_queries(limit: int | None = None, hop: int | None = None) -> list[dict]:
    path = config.GOLD / "queries.csv"
    if not path.exists():
        raise SystemExit("gold/queries.csv missing; finish `hybridrag gold finalize` first")
    with path.open(newline="", encoding="utf-8") as fh:
        rows = [row for row in csv.DictReader(fh) if row.get("qid")]
    if hop:
        rows = [row for row in rows if str(row.get("hops")) == str(hop)]
    return rows[:limit] if limit else rows


def split_ids(value: str) -> list[str]:
    return [part.strip() for part in (value or "").replace(",", ";").split(";") if part.strip()]


def normalize_answer(text: str) -> str:
    text = PUNCT_RE.sub(" ", (text or "").lower())
    return " ".join(token for token in SPACE_RE.sub(" ", text).split() if token not in ARTICLES)


def strip_citation(text: str) -> str:
    """Drop the trailing "(Entry Title)" the generator is told to append."""
    text = (text or "").strip()
    while True:
        stripped = CITATION_RE.sub("", text).strip()
        if stripped == text:
            return text
        text = stripped


def exact_match(predicted: str, gold: str) -> float:
    return float(normalize_answer(predicted) == normalize_answer(gold))


def token_f1(predicted: str, gold: str) -> float:
    pred_tokens = normalize_answer(predicted).split()
    gold_tokens = normalize_answer(gold).split()
    if not pred_tokens and not gold_tokens:
        return 1.0
    if not pred_tokens or not gold_tokens:
        return 0.0
    overlap = sum((Counter(pred_tokens) & Counter(gold_tokens)).values())
    if not overlap:
        return 0.0
    precision = overlap / len(pred_tokens)
    recall = overlap / len(gold_tokens)
    return round(2 * precision * recall / (precision + recall), 4)


def retrieval_scores(retrieved: list[str], gold: list[str], ks: tuple[int, ...] = DEFAULT_KS) -> dict:
    gold_set = set(gold)
    scores: dict[str, float] = {"mrr": 0.0}
    if gold_set:
        for rank, entry_id in enumerate(retrieved, 1):
            if entry_id in gold_set:
                scores["mrr"] = round(1 / rank, 4)
                break
    for k in ks:
        top = retrieved[:k]
        hits = len(set(top) & gold_set)
        scores[f"hit@{k}"] = 1.0 if hits else 0.0
        scores[f"recall@{k}"] = round(hits / len(gold_set), 4) if gold_set else 0.0
        scores[f"precision@{k}"] = round(hits / len(top), 4) if top else 0.0
        first = next((rank for rank, entry_id in enumerate(top, 1) if entry_id in gold_set), None)
        scores[f"mrr@{k}"] = round(1 / first, 4) if first else 0.0
    return scores


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = min(len(ordered) - 1, max(0, math.ceil(q / 100 * len(ordered)) - 1))
    return round(ordered[rank], 4)


def _mean(rows: list[dict], key: str) -> float:
    values = [float(row[key]) for row in rows if key in row]
    return round(sum(values) / len(values), 4) if values else 0.0


def summarize(rows: list[dict], ks: tuple[int, ...] = DEFAULT_KS) -> dict:
    summary: dict = {"queries": len(rows)}
    for k in ks:
        summary[f"hit@{k}"] = _mean(rows, f"hit@{k}")
        summary[f"recall@{k}"] = _mean(rows, f"recall@{k}")
        summary[f"precision@{k}"] = _mean(rows, f"precision@{k}")
        summary[f"mrr@{k}"] = _mean(rows, f"mrr@{k}")
    summary["mrr"] = _mean(rows, "mrr")
    if any("em" in row for row in rows):
        summary["em"] = _mean(rows, "em")
        summary["f1"] = _mean(rows, "f1")
    if any("judge_correct" in row for row in rows):
        summary["judge_accuracy"] = _mean(rows, "judge_correct")
    latency = [float(row["latency_s"]) for row in rows if "latency_s" in row]
    if latency:
        summary["latency_p50_s"] = percentile(latency, 50)
        summary["latency_p95_s"] = percentile(latency, 95)
    return summary


def by_hops(rows: list[dict], ks: tuple[int, ...] = DEFAULT_KS) -> dict:
    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(str(row.get("hops", "?")), []).append(row)
    return {hop: summarize(group, ks) for hop, group in sorted(groups.items())}


def write_results(name: str, rows: list[dict]) -> Path:
    config.RESULTS.mkdir(parents=True, exist_ok=True)
    path = config.RESULTS / name
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path


def compare_results() -> list[dict]:
    """Side-by-side table of every retrieval summary in results/ for the report."""
    from . import retrieval as retrieval_module

    rows = []
    for path in sorted(config.RESULTS.glob("*.summary.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        # score-extraction and other non-retrieval summaries have no method field
        if data.get("method") not in retrieval_module.METHODS:
            continue
        rows.append(
            {
                "file": path.name,
                "method": data.get("method", "?"),
                "queries": data.get("queries", 0),
                "hit@3": data.get("hit@3"),
                "hit@5": data.get("hit@5"),
                "hit@10": data.get("hit@10"),
                "recall@3": data.get("recall@3"),
                "recall@5": data.get("recall@5"),
                "recall@10": data.get("recall@10"),
                "precision@5": data.get("precision@5"),
                "mrr@3": data.get("mrr@3"),
                "mrr@5": data.get("mrr@5"),
                "mrr@10": data.get("mrr@10"),
                "em": data.get("em"),
                "f1": data.get("f1"),
                "judge": data.get("judge_accuracy"),
                "latency_p50_s": data.get("latency_p50_s"),
            }
        )
    return rows


def _parse_json(raw: str | None) -> dict:
    try:
        payload = json.loads(raw or "{}")
        return payload if isinstance(payload, dict) else {}
    except json.JSONDecodeError:
        return {}


def gold_contained(predicted: str, gold: str) -> bool:
    """Deterministic acceptance: the normalized gold phrase appears in the prediction.

    A lexical check cannot detect contradictions ("Canopus was destroyed" contains
    "canopus"); anything beyond presence is the LLM judge's job - the pre-check only
    settles the trivial matches weak judges get wrong.
    """
    gold_phrase = normalize_answer(gold)
    if not gold_phrase:
        return False
    return gold_phrase in normalize_answer(predicted)


def judge_answer(
    question: str,
    gold: str,
    predicted: str,
    client: OpenAI | None = None,
    model: str | None = None,
) -> dict:
    if gold_contained(predicted, gold):
        return {"correct": True, "reason": "gold answer contained in prediction"}
    model = model or config.RAGAS_JUDGE_MODEL
    if model == config.GENERATE_MODEL:
        raise SystemExit("RAGAS_JUDGE_MODEL must differ from the generator (GENERATE_MODEL)")
    client = client or OpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY)
    messages = [
        {"role": "system", "content": JUDGE_SYSTEM},
        {
            "role": "user",
            "content": f"Question: {question}\nGold answer: {gold}\nPredicted answer: {predicted}",
        },
    ]
    try:
        response = client.chat.completions.create(
            model=model, messages=messages, temperature=0, response_format={"type": "json_object"},
            extra_body={"think": False},
        )
    except Exception:  # noqa: BLE001 - some OpenAI-compatible servers reject response_format/think
        try:
            response = client.chat.completions.create(
                model=model, messages=messages, temperature=0, response_format={"type": "json_object"}
            )
        except Exception:  # noqa: BLE001
            response = client.chat.completions.create(model=model, messages=messages, temperature=0)
    payload = _parse_json(response.choices[0].message.content)
    return {"correct": bool(payload.get("correct")), "reason": str(payload.get("reason", ""))[:300]}


def evaluate(
    method: str = "hybrid",
    limit: int | None = None,
    hop: int | None = None,
    ks: tuple[int, ...] = DEFAULT_KS,
    depth: int = 2,
    rerank: bool | None = None,
    generate_answers: bool = False,
    judge: bool = False,
    output: str | None = None,
    with_triples: bool = False,
    mode: str = "rag",
) -> dict:
    if method not in retrieval.METHODS:
        raise SystemExit(f"--method must be one of {', '.join(retrieval.METHODS)}")
    if mode not in generate.MODES:
        raise SystemExit(f"--mode must be one of {', '.join(generate.MODES)}")
    if mode == "closed-book" and not generate_answers:
        # E9 is answer-quality-only; there is nothing to score without answers
        progress.log("evaluate: closed-book mode implies answers (--generate)")
        generate_answers = True
    queries = read_queries(limit, hop)
    if not queries:
        raise SystemExit("no gold queries matched; check gold/queries.csv or --hop")

    entries = load_entries()
    bm25 = retrieval.BM25(entries)
    client = OpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY) if (
        generate_answers or judge or mode == "closed-book"
    ) else None
    progress.log(
        f"evaluate: {len(queries)} queries, method={method}, mode={mode}, "
        f"answers={generate_answers}, judge={judge}"
    )

    records: list[dict] = []
    tracker = progress.bar(queries, len(queries), f"eval-{method}")
    for row in tracker:
        gold_ids = split_ids(row.get("gold_entry_ids", ""))
        record = {
            "qid": row["qid"],
            "question": row["question"],
            "hops": row.get("hops", ""),
            "type": row.get("type", ""),
            "gold_answer": row.get("gold_answer", ""),
            "gold_entry_ids": row.get("gold_entry_ids", ""),
        }
        retrieved: dict = {}
        if mode == "rag":
            started = time.perf_counter()
            retrieved = retrieval.retrieve(
                row["question"],
                method=method,
                top_k=max(ks),
                depth=depth,
                rerank=rerank,
                entries=entries,
                bm25=bm25,
            )
            latency = time.perf_counter() - started
            entry_ids = [item["entry_id"] for item in retrieved["results"]]
            record.update({
                "retrieved": entry_ids,
                "latency_s": round(latency, 4),
                "timings": retrieved.get("timings", {}),
                **retrieval_scores(entry_ids, gold_ids, ks),
            })
            if retrieved.get("error"):
                record["error"] = retrieved["error"]
        if mode == "closed-book" or generate_answers:
            generated = generate.answer(
                row["question"], method=method, mode=mode,
                retrieved=retrieved or None, client=client,
                with_triples=with_triples,
            )
            record["answer"] = generated.get("answer", "")
            record["citations"] = generated.get("citations", [])
            record["context_texts"] = [
                c.get("text", "") for c in generated.get("contexts", []) if c.get("text")
            ]
            core = strip_citation(record["answer"])
            record["em"] = exact_match(core, record["gold_answer"])
            record["f1"] = token_f1(core, record["gold_answer"])
            record["llm_s"] = generated.get("timings", {}).get("llm_s", 0.0)
            if generated.get("error"):
                record["error"] = generated["error"]
            if judge and record["answer"]:
                verdict = judge_answer(
                    row["question"], record["gold_answer"], record["answer"], client=client
                )
                record["judge_correct"] = 1.0 if verdict["correct"] else 0.0
                record["judge_reason"] = verdict["reason"]
        records.append(record)
        tracker.set_postfix(mrr=record.get("mrr"))

    summary = {
        "method": method,
        "generator": config.GENERATE_MODEL,
        "mode": mode,
        "generate": generate_answers,
        "judge": judge,
        "with_triples": with_triples,
        **summarize(records, ks),
        "by_hops": by_hops(records, ks),
    }
    default_name = f"{method}_closed_book.jsonl" if mode == "closed-book" else f"{method}.jsonl"
    path = write_results(output or default_name, records)
    summary_path = path.with_suffix(".summary.json")
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "method": method,
        "queries": len(records),
        "summary": summary,
        "output": str(path),
        "summary_output": str(summary_path),
    }
