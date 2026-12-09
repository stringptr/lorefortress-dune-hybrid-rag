"""RAGAS evaluation over an evaluate results jsonl (E7)."""

from __future__ import annotations

import json

from . import config, progress

METRICS = ("faithfulness", "answer_relevancy", "context_precision", "context_recall")


def load_rows(path: str, limit: int | None = None) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    usable = [row for row in rows if row.get("answer") and row.get("context_texts")]
    if limit:
        usable = usable[:limit]
    return usable


def build_samples(rows: list[dict]) -> list:
    from ragas.dataset_schema import SingleTurnSample

    return [
        SingleTurnSample(
            user_input=row["question"],
            response=row["answer"],
            retrieved_contexts=row["context_texts"],
            reference=row.get("gold_answer", ""),
        )
        for row in rows
    ]


def _scores(frame) -> dict:
    """Mean per metric; fail loudly when ragas silently produced fewer than all four."""
    missing = [metric for metric in METRICS if metric not in frame.columns]
    if missing:
        raise SystemExit(
            f"ragas produced no score for: {', '.join(missing)}; check judge output"
        )
    return {metric: round(float(frame[metric].mean()), 4) for metric in METRICS}


def _metric_counts(frame) -> dict:
    """Cells per metric that actually scored; ragas leaves failed jobs NaN."""
    return {metric: int(frame[metric].notna().sum()) for metric in METRICS}


def run_ragas(
    input_path: str, limit: int | None = None, output: str | None = None
) -> dict:
    from pathlib import Path

    from langchain_ollama import OllamaEmbeddings
    from langchain_openai import ChatOpenAI
    from ragas import evaluate
    from ragas.dataset_schema import EvaluationDataset
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import (
        answer_relevancy,
        context_precision,
        context_recall,
        faithfulness,
    )
    from ragas.run_config import RunConfig

    if config.RAGAS_JUDGE_MODEL == config.GENERATE_MODEL:
        raise SystemExit("RAGAS_JUDGE_MODEL must differ from GENERATE_MODEL")
    rows = load_rows(input_path, limit)
    if not rows:
        raise SystemExit(
            f"no usable rows in {input_path}; run `evaluate --generate` first"
        )

    progress.log(f"ragas: {len(rows)} rows, judge={config.RAGAS_JUDGE_MODEL}")
    judge_kwargs = dict(
        model=config.RAGAS_JUDGE_MODEL,
        base_url=config.LLM_BASE_URL,
        api_key=config.LLM_API_KEY,
        temperature=0,
        # the judge may be a thinking model; reasoning before JSON breaks parsing
        extra_body={"think": False},
    )
    try:
        judge_llm = ChatOpenAI(**judge_kwargs)
    except Exception:  # noqa: BLE001 - older langchain-openai rejects extra_body
        judge_kwargs.pop("extra_body")
        judge_llm = ChatOpenAI(**judge_kwargs)
    judge = LangchainLLMWrapper(judge_llm)
    embeddings = LangchainEmbeddingsWrapper(
        OllamaEmbeddings(
            model=config.RAGAS_EMBED_MODEL, base_url=config.OLLAMA_BASE_URL
        )
    )
    result = evaluate(
        dataset=EvaluationDataset(samples=build_samples(rows)),
        metrics=[faithfulness, answer_relevancy, context_precision, context_recall],
        llm=judge,
        embeddings=embeddings,
        show_progress=True,
        # the judge still runs its thinking phase even with think:false, so each
        # call can take minutes; 16 default workers only queue timeouts behind it
        run_config=RunConfig(timeout=600, max_retries=4, max_workers=2),
    )

    frame = result.to_pandas()
    scores = _scores(frame)
    report = {
        "input": input_path,
        "queries": len(rows),
        "judge": config.RAGAS_JUDGE_MODEL,
        "embedding": config.RAGAS_EMBED_MODEL,
        "metrics": scores,
        # means skip NaN, so a metric scored from few cells looks deceptively solid
        "metric_n": _metric_counts(frame),
    }
    stem = Path(input_path).stem
    path = config.RESULTS / (output or f"ragas_{stem}_summary.json")
    config.RESULTS.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return {**report, "output": str(path)}
