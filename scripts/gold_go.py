"""Batch annotation through the OpenCode CLI while the Go API key is unavailable.

Uses `opencode run` as the transport, which keeps the work inside the existing OpenCode Go
subscription. Candidates are sent in small batches, with per-qid cache so a rerun is cheap.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import config, relations
from .gold import DECISION_FIELDS, QUERY_FIELDS, SHEET_FIELDS
from .parse import load_entries

REPO = config.ROOT
MODELS = {
    "a": "opencode-go/glm-5.3-flash",
    "b": "opencode-go/kimi-k3",
    "adjudicator": "opencode-go/claude-haiku-5-5",
}
BATCH_SIZE = 8
MAX_ATTEMPTS = 3

ANNOTATE_RULES = """You are a strict annotation judge for a Dune knowledge-graph benchmark.
You will receive several candidates. Use ONLY the evidence given for each candidate.
Never use outside Dune knowledge.

For each candidate decide:
- keep: question is valid, unique, and fully answerable from the evidence; gold_answer needs no change.
- fix: idea is valid but the question is ambiguous, too broad, or mis-focused. Rewrite it in "question".
- drop: evidence cannot support a unique answer, the question duplicates another, or it is not practical.
  For drop, gold_answer and gold_entry_ids must be empty strings.

Answer rules:
- gold_answer is short and specific, for example "Leto Atreides II".
- Lists: separate answers with "; ". Aggregation: gold_answer is a number.
- gold_entry_ids: entry slugs shown in parentheses in the context, separated by ";" with no spaces.
  Include every supporting entry, never include seed entries that do not support the answer.
- hops: 1, 2, or 3. type: fact, path, list, or aggregation.
- confidence: number from 0 to 1.
- notes: explain every fix or drop, or note ambiguity.

Return a JSON array only, one object per candidate, in the same order, with exactly these keys:
{"qid": "...", "verdict": "keep", "question": "...", "hops": 1, "type": "fact",
 "gold_answer": "...", "gold_entry_ids": "...", "confidence": 0.0, "notes": "..."}"""

ADJUDICATE_RULES = """You are the adjudicator for a Dune benchmark gold set.
Two annotators labelled the same candidate independently. Decide the final label using ONLY the
evidence. Never use outside Dune knowledge.

Return "drop" when the evidence cannot support a unique answer. If either annotator found a valid
reading the other missed, keep it and state the answer from the evidence.
gold_entry_ids are slugs shown in parentheses in the context, separated by ";" with no spaces.

Return a JSON array only, one object per candidate, in the same order, with exactly these keys:
{"qid": "...", "verdict": "keep", "question": "...", "hops": 1, "type": "fact",
 "gold_answer": "...", "gold_entry_ids": "...", "reason": "..."}"""


def read_csv(name: str) -> list[dict]:
    path = config.GOLD / name
    if not path.exists():
        raise SystemExit(f"missing {path}")
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def write_csv(name: str, rows: list[dict], fields: list[str]) -> Path:
    path = config.GOLD / name
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})
    return path


def split_ids(value: object) -> list[str]:
    if isinstance(value, list):
        parts = [str(item) for item in value]
    else:
        parts = str(value or "").replace(",", ";").split(";")
    return [part.strip() for part in parts if part.strip()]


def slug_universe() -> tuple[set[str], dict[str, str]]:
    entries = load_entries()
    known = {entry["entry_id"] for entry in entries}
    by_title = {relations.normalize(entry["title"]): entry["entry_id"] for entry in entries}
    return known, by_title


def normalize_annotation(data: dict, known: set[str], by_title: dict[str, str]) -> dict:
    verdict = str(data.get("verdict", "")).strip().lower()
    if verdict not in {"keep", "fix", "drop"}:
        verdict = "fix"
    ids: list[str] = []
    for raw in split_ids(data.get("gold_entry_ids")):
        slug = raw.strip("[]() ")
        if slug in known:
            ids.append(slug)
            continue
        mapped = by_title.get(relations.normalize(slug)) or by_title.get(relations.normalize(raw))
        if mapped:
            ids.append(mapped)
    ids = list(dict.fromkeys(ids))
    try:
        hops = int(data.get("hops", 1))
    except (TypeError, ValueError):
        hops = 1
    try:
        confidence = float(data.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0.0
    answer = str(data.get("gold_answer", "")).strip()
    entry_ids = ";".join(ids)
    if verdict == "drop":
        answer, entry_ids = "", ""
    kind = str(data.get("type", "fact")).strip().lower()
    if kind not in {"fact", "path", "list", "aggregation"}:
        kind = "fact"
    return {
        "verdict": verdict,
        "question": str(data.get("question", "")).strip(),
        "hops": hops if hops in {1, 2, 3} else 1,
        "type": kind,
        "gold_answer": answer,
        "gold_entry_ids": entry_ids,
        "confidence": round(max(0.0, min(1.0, confidence)), 3),
        "notes": str(data.get("notes", "")).strip()[:500],
    }


def normalize_decision(data: dict, known: set[str], by_title: dict[str, str]) -> dict:
    base = normalize_annotation(data, known, by_title)
    return {
        "qid": str(data.get("qid", "")),
        "verdict": base["verdict"],
        "question": base["question"],
        "hops": base["hops"],
        "type": base["type"],
        "gold_answer": base["gold_answer"],
        "gold_entry_ids": base["gold_entry_ids"],
        "reason": str(data.get("reason", "")).strip()[:500],
    }


def candidate_block(row: dict) -> str:
    return (
        f"qid: {row['qid']}\n"
        f"Question: {row['draft_question']}\n"
        f"Draft hops: {row['hops']}\n"
        f"Draft type: {row['type']}\n"
        f"Seed entries: {row['seed_entry_ids']}\n"
        f"Relation evidence: {row['seed_evidence']}\n"
        f"Context:\n{row['context']}\n"
    )


def adjudication_block(row: dict, sheet: dict) -> str:
    return (
        f"qid: {row['qid']}\n"
        f"Question: {row['question']}\n"
        f"Draft hops: {row['hops']}\n"
        f"Draft type: {row['type']}\n"
        f"Seed entries: {row['seed_entry_ids']}\n"
        f"Relation evidence: {sheet.get('seed_evidence', '')}\n"
        f"Annotator A: verdict={row['a_verdict']} hops={row['a_hops']} "
        f"answer={row['a_answer']} entries={row['a_entry_ids']}\n"
        f"Annotator B: verdict={row['b_verdict']} hops={row['b_hops']} "
        f"answer={row['b_answer']} entries={row['b_entry_ids']}\n"
        f"Context:\n{sheet.get('context', '')}\n"
    )


def run_prompt(model: str, prompt: str, timeout: int = 600) -> str:
    cmd = ["opencode", "run", "--archived", "--format", "json", "-m", model, prompt]
    proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=timeout)
    parts: list[str] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        part = event.get("part") or {}
        if event.get("type") == "text" and part.get("text"):
            parts.append(part["text"])
    return "".join(parts)


def extract_array(text: str) -> list[dict] | None:
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end <= start:
        return None
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return [item for item in payload if isinstance(item, dict)]


def extract_object(text: str) -> dict | None:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def ask_batch(model: str, rules: str, prompts: list[str], retry_note: str) -> list[dict]:
    joined = "\n".join(
        f"Candidate {index + 1}:\n{prompt}" for index, prompt in enumerate(prompts)
    )
    text = run_prompt(model, f"{rules}\n\n{joined}\n{retry_note}")
    return extract_array(text) or []


def annotate(annotator: str, model: str, workers: int, limit: int | None) -> dict:
    sheet_name = f"annotation_{annotator}.csv"
    rows = read_csv(sheet_name)
    target = rows[:limit] if limit else rows
    known, by_title = slug_universe()

    cache_dir = config.GOLD_CACHE / "go" / f"annotator_{annotator}"
    cache_dir.mkdir(parents=True, exist_ok=True)

    pending = [row for row in target if not (cache_dir / f"{row['qid']}.json").exists()]
    print(f"annotate-{annotator}: {len(target)} rows, {len(pending)} pending, model {model}", flush=True)

    batches = [pending[i : i + BATCH_SIZE] for i in range(0, len(pending), BATCH_SIZE)]
    done = 0

    def work(batch: list[dict]) -> None:
        qids = {row["qid"] for row in batch}
        attempts = 0
        missing = batch
        while missing and attempts < MAX_ATTEMPTS:
            note = (
                "Return the JSON array now."
                if attempts == 0
                else "Return ONLY the JSON array. Every qid must appear exactly once."
            )
            items = ask_batch(model, ANNOTATE_RULES, [candidate_block(row) for row in missing], note)
            got = {}
            for item in items:
                qid = str(item.get("qid", ""))
                if qid in qids:
                    got[qid] = item
            for row in missing:
                if row["qid"] in got:
                    normalized = normalize_annotation(got[row["qid"]], known, by_title)
                    if not normalized["question"]:
                        normalized["question"] = row["draft_question"]
                    if normalized["verdict"] == "drop" or normalized["gold_answer"]:
                        (cache_dir / f"{row['qid']}.json").write_text(
                            json.dumps(normalized, ensure_ascii=False, indent=1), encoding="utf-8"
                        )
            missing = [row for row in missing if not (cache_dir / f"{row['qid']}.json").exists()]
            attempts += 1
        if missing:
            print(f"  batch left {len(missing)} unresolved: {[r['qid'] for r in missing]}", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(work, batch) for batch in batches]
        for future in as_completed(futures):
            future.result()
            done += 1
            print(f"  batch {done}/{len(batches)} finished", flush=True)

    results = []
    unresolved = 0
    for row in rows:
        cache = cache_dir / f"{row['qid']}.json"
        if cache.exists():
            merged = {**row, **json.loads(cache.read_text(encoding="utf-8"))}
            results.append(merged)
        else:
            results.append(row)
    unresolved = sum(1 for row in target if not (cache_dir / f"{row['qid']}.json").exists())
    path = write_csv(sheet_name, results, SHEET_FIELDS)
    return {
        "annotator": annotator,
        "model": model,
        "rows": len(results),
        "unresolved": unresolved,
        "output": str(path),
    }


def adjudicate(model: str, workers: int, limit: int | None) -> dict:
    rows = [row for row in read_csv("adjudication.csv")
            if str(row.get("needs_adjudication", "")).lower() == "true"]
    if not rows:
        raise SystemExit("no disagreements in adjudication.csv")
    if limit:
        rows = rows[:limit]
    sheets = {row["qid"]: row for row in read_csv("annotation_a.csv")}
    known, by_title = slug_universe()

    cache_dir = config.GOLD_CACHE / "go" / "adjudicator"
    cache_dir.mkdir(parents=True, exist_ok=True)
    pending = [row for row in rows if not (cache_dir / f"{row['qid']}.json").exists()]
    print(f"adjudicate: {len(rows)} rows, {len(pending)} pending, model {model}", flush=True)

    batches = [pending[i : i + BATCH_SIZE] for i in range(0, len(pending), BATCH_SIZE)]
    done = 0

    def work(batch: list[dict]) -> None:
        qids = {row["qid"] for row in batch}
        missing = batch
        attempts = 0
        while missing and attempts < MAX_ATTEMPTS:
            prompts = [adjudication_block(row, sheets.get(row["qid"], {})) for row in missing]
            note = "Return the JSON array now." if attempts == 0 else "Return ONLY the JSON array, every qid once."
            items = ask_batch(model, ADJUDICATE_RULES, prompts, note)
            got = {str(item.get("qid")): item for item in items if str(item.get("qid")) in qids}
            for row in missing:
                if row["qid"] in got:
                    decision = normalize_decision(got[row["qid"]], known, by_title)
                    if not decision["question"]:
                        decision["question"] = row["question"]
                    (cache_dir / f"{row['qid']}.json").write_text(
                        json.dumps(decision, ensure_ascii=False, indent=1), encoding="utf-8"
                    )
            missing = [row for row in missing if not (cache_dir / f"{row['qid']}.json").exists()]
            attempts += 1
        if missing:
            print(f"  batch left {len(missing)} unresolved: {[r['qid'] for r in missing]}", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(work, batch) for batch in batches]
        for future in as_completed(futures):
            future.result()
            done += 1
            print(f"  batch {done}/{len(batches)} finished", flush=True)

    decisions = []
    for row in rows:
        cache = cache_dir / f"{row['qid']}.json"
        if cache.exists():
            decisions.append(json.loads(cache.read_text(encoding="utf-8")))
    path = write_csv("decisions.csv", decisions, DECISION_FIELDS)
    return {"model": model, "rows": len(decisions), "unresolved": len(rows) - len(decisions),
            "output": str(path)}


def postprocess() -> dict:
    """Normalize generated list/aggregation rows against the graph seeds.

    The generator builds these rows from hub inbound edges, so the correct answer set is
    seed_entry_ids without the hub. Annotators sometimes add the hub or leave a placeholder
    answer; both make gold_answer and gold_entry_ids disagree.
    """
    rows = read_csv("queries.csv")
    candidates = {row["qid"]: row for row in read_csv("candidates.csv")}
    titles = {entry["entry_id"]: entry["title"] for entry in load_entries()}
    fixed = 0
    for row in rows:
        if row.get("type") not in {"list", "aggregation"}:
            continue
        question = row.get("question", "").lower()
        if not question.startswith(("list the entries", "how many entries")):
            continue
        seeds = split_ids(candidates.get(row["qid"], {}).get("seed_entry_ids"))
        subjects = seeds[1:]
        if not subjects:
            continue
        row["gold_entry_ids"] = ";".join(subjects)
        if row["type"] == "aggregation":
            row["gold_answer"] = str(len(subjects))
        else:
            row["gold_answer"] = "; ".join(titles.get(slug, slug) for slug in subjects)
        fixed += 1
    path = write_csv("queries.csv", rows, QUERY_FIELDS)
    return {"fixed": fixed, "rows": len(rows), "output": str(path)}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="gold_go", description="Batch gold annotation through opencode run")
    sub = parser.add_subparsers(dest="command", required=True)

    annotate_p = sub.add_parser("annotate")
    annotate_p.add_argument("--annotator", choices=["a", "b"], required=True)
    annotate_p.add_argument("--model", default=None)
    annotate_p.add_argument("--workers", type=int, default=3)
    annotate_p.add_argument("--limit", type=int, default=None)

    adjudicate_p = sub.add_parser("adjudicate")
    adjudicate_p.add_argument("--model", default=None)
    adjudicate_p.add_argument("--workers", type=int, default=3)
    adjudicate_p.add_argument("--limit", type=int, default=None)

    sub.add_parser("postprocess")

    args = parser.parse_args(argv)
    if args.command == "annotate":
        model = args.model or MODELS[args.annotator]
        print(json.dumps(annotate(args.annotator, model, args.workers, args.limit), indent=2))
    elif args.command == "adjudicate":
        model = args.model or MODELS["adjudicator"]
        print(json.dumps(adjudicate(model, args.workers, args.limit), indent=2))
    else:
        print(json.dumps(postprocess(), indent=2))


if __name__ == "__main__":
    main()
