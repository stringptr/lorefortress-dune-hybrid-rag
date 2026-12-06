"""Gold query set via two LLM annotators and one LLM adjudicator (CSV artifacts)."""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

from openai import OpenAI

from . import config, progress, relations
from .parse import load_entries

LIST_SEP = ";"
ANNOTATION_FIELDS = [
    "qid", "verdict", "question", "hops", "type",
    "gold_answer", "gold_entry_ids", "confidence", "notes",
]
CANDIDATE_FIELDS = ["qid", "question", "hops", "type", "seed_entry_ids", "seed_evidence"]
SHEET_FIELDS = [
    "qid", "draft_question", "hops", "type", "seed_entry_ids", "seed_evidence", "context",
    "verdict", "question", "gold_answer", "gold_entry_ids", "confidence", "notes",
]
EDITABLE_FIELDS = ["verdict", "question", "hops", "type", "gold_answer", "gold_entry_ids", "confidence", "notes"]
ADJUDICATION_FIELDS = [
    "qid", "question", "hops", "type", "seed_entry_ids",
    "a_verdict", "a_question", "a_hops", "a_answer", "a_entry_ids", "a_confidence",
    "b_verdict", "b_question", "b_hops", "b_answer", "b_entry_ids", "b_confidence",
    "answer_match", "entries_jaccard", "hops_match", "needs_adjudication",
]
DECISION_FIELDS = ["qid", "verdict", "question", "hops", "type", "gold_answer", "gold_entry_ids", "reason"]
ADJUDICATION_SHEET_FIELDS = [
    "qid", "draft_question", "hops", "type", "seed_entry_ids", "seed_evidence", "context",
    "a_verdict", "a_question", "a_hops", "a_answer", "a_entry_ids", "a_confidence",
    "b_verdict", "b_question", "b_hops", "b_answer", "b_entry_ids", "b_confidence",
    "answer_match", "entries_jaccard", "hops_match",
    "verdict", "question", "gold_answer", "gold_entry_ids", "reason",
]
QUERY_FIELDS = ["qid", "question", "hops", "type", "gold_answer", "gold_entry_ids", "source"]

# Draft allocation per bucket (1-hop, 2-hop, 3-hop, list/aggregation), ~10% over target.
DEFAULT_PLAN = (36, 36, 24, 13)
# Final query-set target after annotation/adjudication drops.
TARGET_MIX = {1: 33, 2: 33, 3: 22, "list": 12}
TARGET_TOLERANCE = 3
MAX_PER_ENTRY = 4
LIST_TYPES = {"list", "aggregation"}


def _csv_path(name: str) -> Path:
    return config.GOLD / name


def read_csv(name: str) -> list[dict]:
    path = _csv_path(name)
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def write_csv(name: str, rows: list[dict], fields: list[str]) -> Path:
    config.GOLD.mkdir(parents=True, exist_ok=True)
    path = _csv_path(name)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})
    return path


def _sheet_context(entry_ids: list[str], by_id: dict, max_chars: int = 2000) -> str:
    """Compact card facts, with a per-entry budget so every seed slug stays visible."""
    entries = [by_id[eid] for eid in entry_ids if eid in by_id]
    if not entries:
        return ""
    budget = max(60, max_chars // len(entries))
    parts: list[str] = []
    for entry in entries:
        facts = "; ".join(f"{f['key']}: {f['value']}" for f in entry.get("facts", []))
        if not facts:
            facts = (entry.get("tldr") or entry.get("lead") or "")[:240]
        line = f"{entry['title']} ({entry['entry_id']}): {facts}"
        if len(line) > budget:
            line = line[:budget].rstrip() + "..."
        parts.append(line)
    return "\n".join(parts)[:max_chars]


def sheets(force: bool = False) -> dict:
    """Prefilled CSV sheets for human annotators A and B."""
    candidates = read_csv("candidates.csv")
    if not candidates:
        raise SystemExit("no candidates; run `hybridrag gold draft` first")
    targets = [f"annotation_{name}.csv" for name in ("a", "b")]
    if not force:
        for name in targets:
            existing = read_csv(name)
            if any(str(row.get(field, "")).strip() for row in existing
                   for field in ("verdict", "gold_answer", "gold_entry_ids", "confidence", "notes")):
                raise SystemExit(f"{name} already has annotations; re-run with --force to overwrite")

    by_id = {e["entry_id"]: e for e in load_entries()}
    files: list[str] = []
    for name in targets:
        rows = []
        for candidate in candidates:
            rows.append(
                {
                    "qid": candidate["qid"],
                    "draft_question": candidate["question"],
                    "hops": candidate["hops"],
                    "type": candidate["type"],
                    "seed_entry_ids": candidate["seed_entry_ids"],
                    "seed_evidence": candidate["seed_evidence"],
                    "context": _sheet_context(_split_ids(candidate["seed_entry_ids"]), by_id),
                    "question": candidate["question"],
                }
            )
        files.append(str(write_csv(name, rows, SHEET_FIELDS)))
    progress.log(f"sheets: {len(candidates)} rows -> {', '.join(targets)}")
    return {"rows": len(candidates), "files": files}


def check_sheets() -> dict:
    """Report blank or invalid cells before merging; never changes files."""
    entries = load_entries()
    known = {entry["entry_id"] for entry in entries} | set(relations.build_index(entries).values())
    duplicates: set[str] = set()
    report: dict[str, dict] = {}
    for annotator in ("a", "b"):
        rows = [row for row in read_csv(f"annotation_{annotator}.csv") if row.get("qid")]
        unknown: Counter[str] = Counter()
        qids: Counter[str] = Counter()
        blank_verdict = blank_answer = blank_entries = invalid = 0
        for row in rows:
            qids[row["qid"]] += 1
            verdict = str(row.get("verdict", "")).strip()
            if not verdict:
                blank_verdict += 1
            elif verdict not in {"keep", "fix", "drop"}:
                invalid += 1
            if not str(row.get("gold_answer", "")).strip():
                blank_answer += 1
            ids = [eid.strip() for eid in _split_ids(row.get("gold_entry_ids", ""))]
            if not ids:
                blank_entries += 1
            for eid in ids:
                if eid not in known:
                    unknown[eid] += 1
        duplicates.update(qid for qid, count in qids.items() if count > 1)
        report[annotator] = {
            "rows": len(rows),
            "blank_verdict": blank_verdict,
            "invalid_verdict": invalid,
            "blank_answer": blank_answer,
            "blank_entry_ids": blank_entries,
            "unknown_entry_ids": unknown.most_common(10),
        }

    decisions = read_csv("decisions.csv")
    adjudication = read_csv("adjudication.csv")
    in_adjudication = {r["qid"] for r in adjudication}
    disagreements = {r["qid"] for r in adjudication
                     if str(r.get("needs_adjudication", "")).lower() == "true"}
    unknown_decisions: Counter[str] = Counter()
    decided_qids: Counter[str] = Counter()
    blank_verdict = invalid = blank_answer = 0
    decided: set[str] = set()
    for row in decisions:
        qid = str(row.get("qid", "")).strip()
        if not qid:
            continue
        decided_qids[qid] += 1
        verdict = str(row.get("verdict", "")).strip()
        if not verdict:
            blank_verdict += 1
        elif verdict not in {"keep", "fix", "drop"}:
            invalid += 1
        else:
            decided.add(qid)
        if verdict != "drop" and not str(row.get("gold_answer", "")).strip():
            blank_answer += 1
        for eid in _split_ids(row.get("gold_entry_ids", "")):
            if eid not in known:
                unknown_decisions[eid] += 1
    duplicates.update(qid for qid, count in decided_qids.items() if count > 1)
    return {
        "annotators": report,
        "decisions": {
            "rows": len(decisions),
            "blank_verdict": blank_verdict,
            "invalid_verdict": invalid,
            "blank_answer": blank_answer,
            "unknown_entry_ids": unknown_decisions.most_common(10),
            "not_in_adjudication": sorted(q for q in decided_qids if q not in in_adjudication),
            "undecided_disagreements": sorted(disagreements - decided),
        },
        "duplicate_qids": sorted(duplicates),
    }



def _split_ids(value: str) -> list[str]:
    return [part for part in (value or "").replace(",", LIST_SEP).split(LIST_SEP) if part.strip()]


def jaccard(left: list[str], right: list[str]) -> float:
    a, b = set(left), set(right)
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def agreement(a: dict, b: dict) -> dict:
    answer_match = relations.normalize(a.get("gold_answer", "")) == relations.normalize(b.get("gold_answer", ""))
    entries = jaccard(_split_ids(a.get("gold_entry_ids", "")), _split_ids(b.get("gold_entry_ids", "")))
    hops_match = str(a.get("hops", "")) == str(b.get("hops", ""))
    both_kept = a.get("verdict") != "drop" and b.get("verdict") != "drop"
    needs = not (answer_match and hops_match and entries >= 0.5 and both_kept)
    return {
        "answer_match": answer_match,
        "entries_jaccard": round(entries, 3),
        "hops_match": hops_match,
        "needs_adjudication": needs,
    }


def kappa(pairs: list[tuple[str, str]]) -> float:
    pairs = [(str(a), str(b)) for a, b in pairs if a != "" and b != ""]
    if not pairs:
        return 0.0
    labels = {label for pair in pairs for label in pair}
    po = sum(1 for a, b in pairs if a == b) / len(pairs)
    pe = sum(
        (sum(1 for a, _ in pairs if a == label) / len(pairs))
        * (sum(1 for _, b in pairs if b == label) / len(pairs))
        for label in labels
    )
    return round((po - pe) / (1 - pe), 3) if pe != 1 else 1.0


# ---------------------------------------------------------------- draft

def _adjacency(entries: list[dict]) -> dict[str, list[dict]]:
    index = relations.build_index(entries)
    adj: dict[str, list[dict]] = {}
    for entry in entries:
        for edge in relations.card_relations(entry, index):
            adj.setdefault(edge["source"], []).append(
                {"label": edge["label"], "key": edge["key"], "value": edge["value"], "target": edge["target"]}
            )
        for target in entry["prose_links"]:
            if target in index.values():
                adj.setdefault(entry["entry_id"], []).append(
                    {"label": "MENTIONS", "key": "", "value": "", "target": target}
                )
        for kind, targets in (("followed_from", entry["followed_from"]), ("mentioned_in", entry["mentioned_in"])):
            for target in targets:
                if target in index.values():
                    adj.setdefault(entry["entry_id"], []).append(
                        {"label": "RELATED_TO", "key": kind, "value": "", "target": target}
                    )
    for node, edges in adj.items():
        edges.sort(key=lambda e: (e["label"], e["key"], e["target"]))
    return adj


def draft(
    limit: int | None = None,
    polish: bool = True,
    plan: tuple[int, int, int, int] | None = None,
) -> dict:
    entries = load_entries()
    titles = {e["entry_id"]: e["title"] for e in entries}
    adj = _adjacency(entries)
    return _draft_impl(entries, titles, adj, limit, polish, plan or DEFAULT_PLAN)


def parse_plan(text: str) -> tuple[int, int, int, int]:
    try:
        values = tuple(int(part) for part in text.split(","))
    except ValueError as exc:
        raise SystemExit("--plan must be four comma-separated integers, e.g. 36,36,24,13") from exc
    if len(values) != 4 or any(v < 0 for v in values):
        raise SystemExit("--plan must be four non-negative integers, e.g. 36,36,24,13")
    return values  # type: ignore[return-value]


def _seed_order(entries: list[dict], adj: dict[str, list[dict]]) -> list[str]:
    """Round-robin across categories so no single entry dominates the draft."""
    buckets: dict[str, list[str]] = {}
    for entry in entries:
        if entry["entry_id"] not in adj:
            continue
        category = (entry.get("categories") or ["Uncategorized"])[0]
        buckets.setdefault(category, []).append(entry["entry_id"])
    order: list[str] = []
    queues = [sorted(ids) for _, ids in sorted(buckets.items())]
    while any(queues):
        for queue in queues:
            if queue:
                order.append(queue.pop(0))
    return order


def _draft_impl(entries, titles, adj, limit, polish, plan):
    """Build candidates with full node paths (start + edge targets)."""
    candidates: list[dict] = []
    seen: set[tuple] = set()
    seen_questions: set[str] = set()
    seeds = _seed_order(entries, adj)

    progress.log(f"draft: target {plan} candidates")
    for hops, cap in zip((1, 2, 3), plan[:3]):
        count = 0
        for start in seeds:
            if count >= cap:
                break
            room = min(MAX_PER_ENTRY, cap - count)
            for path in _paths_from(adj, start, hops, room):
                node_ids = [start] + [edge["target"] for edge in path]
                signature = (hops, tuple(node_ids))
                question = _template_question(titles, node_ids, path, hops)
                key = relations.normalize(question)
                if signature in seen or key in seen_questions:
                    continue
                seen.add(signature)
                seen_questions.add(key)
                evidence = " | ".join(
                    f"{titles.get(node_ids[i], node_ids[i])} -[{edge['label']}"
                    + (f":{edge['key']}" if edge["key"] else "")
                    + f"]-> {titles.get(edge['target'], edge['target'])}"
                    for i, edge in enumerate(path)
                )
                candidates.append(
                    {
                        "hops": hops,
                        "type": "fact" if hops == 1 else "path",
                        "question": question,
                        "seed_entry_ids": LIST_SEP.join(node_ids),
                        "seed_evidence": evidence,
                    }
                )
                count += 1
                if count >= cap:
                    break
        progress.log(f"draft: {hops}-hop {count}/{cap}")

    fanout = _fanout_candidates(adj, titles, plan[3])
    progress.log(f"draft: list/aggregation {len(fanout)}/{plan[3]}")
    for row in fanout:
        key = relations.normalize(row["question"])
        if key in seen_questions:
            continue
        seen_questions.add(key)
        candidates.append(row)

    if polish:
        _polish(candidates, entries)
    if limit:
        candidates = candidates[:limit]
    rows = [{"qid": f"q{i + 1:04d}", **c} for i, c in enumerate(candidates)]
    path = write_csv("candidates.csv", rows, CANDIDATE_FIELDS)
    return {
        "candidates": len(rows),
        "by_hops": dict(Counter(str(r["hops"]) for r in rows)),
        "by_type": dict(Counter(r["type"] for r in rows)),
        "output": str(path),
    }


def _paths_from(adj, start, depth, cap):
    found = []
    stack = [(start, [])]
    while stack and len(found) < cap:
        node, path = stack.pop()
        if len(path) == depth:
            found.append(path)
            continue
        for edge in reversed(adj.get(node, [])):
            if edge["target"] == start:
                continue
            stack.append((edge["target"], path + [edge]))
    return found


def _fanout_candidates(adj, titles, cap):
    """List/aggregation questions from hubs with several inbound edges."""
    inbound: dict[str, list[tuple[str, str]]] = {}
    for source, edges in adj.items():
        for edge in edges:
            inbound.setdefault(edge["target"], []).append((source, edge["label"]))
    rows: list[dict] = []
    for hub, pairs in sorted(inbound.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        by_label: dict[str, list[str]] = {}
        for source, label in pairs:
            by_label.setdefault(label, []).append(source)
        for label, subjects in sorted(by_label.items()):
            subjects = sorted(set(subjects))
            if len(subjects) < 2:
                continue
            phrase = _fanout_phrase(label)
            hub_title = titles.get(hub, hub)
            evidence = f"{hub_title} <-[{label}]- " + ", ".join(
                titles.get(s, s) for s in subjects
            )
            for kind in ("list", "aggregation"):
                if len(rows) >= cap:
                    return rows
                if kind == "list" and len(subjects) < 3:
                    continue
                if label == "MENTIONS":
                    question = (
                        f"List the entries that mention {hub_title}."
                        if kind == "list"
                        else f"How many entries mention {hub_title}?"
                    )
                else:
                    question = (
                        f"List the entries recorded as {phrase} {hub_title}."
                        if kind == "list"
                        else f"How many entries are recorded as {phrase} {hub_title}?"
                    )
                rows.append(
                    {
                        "hops": 1,
                        "type": kind,
                        "question": question,
                        "seed_entry_ids": LIST_SEP.join([hub, *subjects]),
                        "seed_evidence": evidence,
                    }
                )
    return rows


def _fanout_phrase(label: str) -> str:
    return {
        "MEMBER_OF_HOUSE": "members of",
        "RULED": "rulers of",
        "LOCATED_IN": "located in",
        "MENTIONS": "that mention",
    }.get(label, f"linked by {label} to")


def _template_question(titles, node_ids, path, hops):
    start = titles.get(node_ids[0], node_ids[0])
    if hops == 1:
        return f"What is the {path[0]['label']} recorded for {start}?"
    labels = " then ".join(edge["label"] for edge in path)
    return f"Starting from {start}, follow {labels}; which entry is reached?"


def _polish(candidates, entries):
    client = _client()
    by_id = {e["entry_id"]: e for e in entries}
    progress.log(f"polish: {len(candidates)} candidates with {config.LLM_MODEL}")
    for row in progress.bar(candidates, len(candidates), "polish"):
        context = _context(_split_ids(row["seed_entry_ids"]), by_id)
        prompt = (
            "Rewrite this into one natural research question. Keep it answerable from the "
            f"evidence only. Return JSON {{\"question\": str}}.\n\nDraft: {row['question']}\n"
            f"Evidence:\n{context}"
        )
        try:
            data = _chat_json(client, config.LLM_MODEL, prompt)
            if data.get("question"):
                row["question"] = str(data["question"])
        except Exception:  # noqa: BLE001 - polish is best-effort
            continue


# ---------------------------------------------------------------- annotate

ANNOTATE_SYSTEM = """You are a strict annotation judge for a Dune knowledge-graph benchmark.
You receive one candidate question and the seed entries it was drawn from, with facts and text
excerpts. Decide whether the question is valid and answerable from the given evidence, and fill
the gold fields.

Return JSON only:
{"verdict": "keep"|"fix"|"drop",
 "question": str,
 "hops": 1|2|3,
 "type": "fact"|"list"|"path"|"aggregation",
 "gold_answer": str,
 "gold_entry_ids": [str],
 "confidence": 0.0-1.0,
 "notes": str}

Rules: answer only from the evidence; "fix" if you rewrote the question; "drop" if the evidence
does not support a unique answer; gold_entry_ids are entry slugs backing the answer (may be empty)."""


def _client() -> OpenAI:
    return OpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY)


def _chat_json(client: OpenAI, model: str, prompt: str, system: str | None = None) -> dict:
    messages = ([{"role": "system", "content": system}] if system else []) + [
        {"role": "user", "content": prompt}
    ]
    kwargs = {"model": model, "messages": messages, "temperature": 0}
    try:
        response = client.chat.completions.create(response_format={"type": "json_object"}, **kwargs)
    except Exception:  # noqa: BLE001 - endpoint may reject response_format
        response = client.chat.completions.create(**kwargs)
    data = _parse_json(response.choices[0].message.content)
    if data:
        return data
    retry = client.chat.completions.create(
        model=model,
        messages=messages + [{"role": "user", "content": "Return only the JSON object."}],
        temperature=0,
    )
    return _parse_json(retry.choices[0].message.content)


def _parse_json(raw: str | None) -> dict:
    try:
        payload = json.loads(raw or "{}")
        return payload if isinstance(payload, dict) else {}
    except json.JSONDecodeError:
        return {}


def _context(entry_ids: list[str], by_id: dict, max_chars: int = 1200) -> str:
    parts = []
    for eid in entry_ids:
        entry = by_id.get(eid)
        if not entry:
            continue
        facts = "; ".join(f"{f['key']}: {f['value']}" for f in entry["facts"])
        text = (entry.get("lead", "") + " " + (entry.get("tldr") or "") + " "
                + " ".join(s["text"] for s in entry.get("sections", [])[:2]))[:max_chars]
        parts.append(f"### {entry['title']} ({eid})\nFacts: {facts}\nText: {text}")
    return "\n\n".join(parts)


def _normalize_annotation(qid: str, data: dict) -> dict:
    hops = data.get("hops", 1)
    try:
        hops = int(hops)
    except (TypeError, ValueError):
        hops = 1
    ids = data.get("gold_entry_ids") or []
    if not isinstance(ids, list):
        ids = [ids]
    try:
        confidence = float(data.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0.0
    verdict = data.get("verdict", "fix")
    if verdict not in {"keep", "fix", "drop"}:
        verdict = "fix"
    return {
        "qid": qid,
        "verdict": verdict,
        "question": str(data.get("question", "")),
        "hops": hops if hops in {1, 2, 3} else 1,
        "type": str(data.get("type", "fact")),
        "gold_answer": str(data.get("gold_answer", "")),
        "gold_entry_ids": LIST_SEP.join(str(i) for i in ids if str(i).strip()),
        "confidence": round(max(0.0, min(1.0, confidence)), 3),
        "notes": str(data.get("notes", ""))[:500],
    }


def annotate(annotator: str, limit: int | None = None) -> dict:
    if annotator not in {"a", "b"}:
        raise SystemExit("--annotator must be a or b")
    model = config.GOLD_ANNOTATOR_A_MODEL if annotator == "a" else config.GOLD_ANNOTATOR_B_MODEL
    candidates = read_csv("candidates.csv")
    if not candidates:
        raise SystemExit("no candidates; run `hybridrag gold draft` first")
    if limit:
        candidates = candidates[:limit]
    entries = load_entries()
    by_id = {e["entry_id"]: e for e in entries}

    cache_dir = config.GOLD_CACHE / f"annotator_{annotator}"
    cache_dir.mkdir(parents=True, exist_ok=True)
    client = _client()
    done = cached = 0
    progress.log(f"annotate-{annotator}: {len(candidates)} candidates with {model}")
    tracker = progress.bar(candidates, len(candidates), f"annotate-{annotator}")
    for row in tracker:
        qid = row["qid"]
        cache = cache_dir / f"{qid}.json"
        if cache.exists():
            cached += 1
            tracker.set_postfix(done=done, cached=cached)
            continue
        prompt = (
            f"Question: {row['question']}\nHops (draft): {row['hops']}\n"
            f"Seed entries:\n{_context(_split_ids(row['seed_entry_ids']), by_id)}"
        )
        announcement = _normalize_annotation(qid, _chat_json(client, model, prompt, ANNOTATE_SYSTEM))
        cache.write_text(json.dumps(announcement, ensure_ascii=False, indent=1), encoding="utf-8")
        done += 1
        tracker.set_postfix(done=done, cached=cached)

    rows = [
        json.loads((cache_dir / f"{row['qid']}.json").read_text(encoding="utf-8"))
        for row in candidates
        if (cache_dir / f"{row['qid']}.json").exists()
    ]
    path = write_csv(f"annotation_{annotator}.csv", rows, ANNOTATION_FIELDS)
    return {"annotator": annotator, "model": model, "annotated": done, "cached": cached,
            "rows": len(rows), "output": str(path)}


# ---------------------------------------------------------------- merge / adjudicate

def merge() -> dict:
    a_rows = {r["qid"]: r for r in read_csv("annotation_a.csv")}
    b_rows = {r["qid"]: r for r in read_csv("annotation_b.csv")}
    candidates = read_csv("candidates.csv")
    if not a_rows or not b_rows:
        raise SystemExit("missing annotation_a.csv or annotation_b.csv")
    rows = []
    disagreements = 0
    for cand in progress.bar(candidates, len(candidates), "merge"):
        qid = cand["qid"]
        a, b = a_rows.get(qid), b_rows.get(qid)
        if not a or not b:
            continue
        metrics = agreement(a, b)
        disagreements += int(metrics["needs_adjudication"])
        rows.append(
            {
                "qid": qid,
                "question": cand["question"],
                "hops": cand["hops"],
                "type": cand["type"],
                "seed_entry_ids": cand["seed_entry_ids"],
                "a_verdict": a["verdict"], "a_question": a["question"], "a_hops": a["hops"],
                "a_answer": a["gold_answer"], "a_entry_ids": a["gold_entry_ids"],
                "a_confidence": a["confidence"],
                "b_verdict": b["verdict"], "b_question": b["question"], "b_hops": b["hops"],
                "b_answer": b["gold_answer"], "b_entry_ids": b["gold_entry_ids"],
                "b_confidence": b["confidence"],
                **metrics,
            }
        )
    path = write_csv("adjudication.csv", rows, ADJUDICATION_FIELDS)
    return {"rows": len(rows), "needs_adjudication": disagreements,
            "answer_agreement": round(1 - disagreements / len(rows), 3) if rows else 0,
            "output": str(path)}


def adjudicate_sheet(all_rows: bool = False, force: bool = False) -> dict:
    """Prefilled decisions.csv for a human adjudicator after `gold merge`."""
    rows = read_csv("adjudication.csv")
    if not rows:
        raise SystemExit("no adjudication.csv; run `hybridrag gold merge` first")
    if not all_rows:
        rows = [r for r in rows if str(r.get("needs_adjudication", "")).lower() == "true"]
    existing = read_csv("decisions.csv")
    if not force and any(str(r.get("verdict", "")).strip() for r in existing):
        raise SystemExit("decisions.csv already has decisions; re-run with --force to overwrite")

    candidates = {r["qid"]: r for r in read_csv("candidates.csv")}
    by_id = {e["entry_id"]: e for e in load_entries()}
    sheet: list[dict] = []
    for row in rows:
        candidate = candidates.get(row["qid"], {})
        seed_ids = row.get("seed_entry_ids") or candidate.get("seed_entry_ids", "")
        question = candidate.get("question") or row.get("question", "")
        entry = {
            "qid": row["qid"],
            "draft_question": question,
            "hops": row.get("hops", ""),
            "type": row.get("type", ""),
            "seed_entry_ids": seed_ids,
            "seed_evidence": candidate.get("seed_evidence", ""),
            "context": _sheet_context(_split_ids(seed_ids), by_id),
            "question": question,
        }
        for field in (
            "a_verdict", "a_question", "a_hops", "a_answer", "a_entry_ids", "a_confidence",
            "b_verdict", "b_question", "b_hops", "b_answer", "b_entry_ids", "b_confidence",
            "answer_match", "entries_jaccard", "hops_match",
        ):
            entry[field] = row.get(field, "")
        sheet.append(entry)
    path = write_csv("decisions.csv", sheet, ADJUDICATION_SHEET_FIELDS)
    progress.log(f"adjudicate-sheet: {len(sheet)} rows -> decisions.csv")
    return {"rows": len(sheet), "output": str(path), "all": all_rows}


ADJUDICATE_SYSTEM = """You are the adjudicator for a Dune benchmark gold set. Two annotators
independently labelled one candidate question. Decide the final label using only the evidence.
Return JSON only:
{"verdict": "keep"|"fix"|"drop", "question": str, "hops": 1|2|3, "type": str,
 "gold_answer": str, "gold_entry_ids": [str], "reason": str}
"drop" when the evidence cannot support a unique answer."""


def adjudicate(only_disagreements: bool = True, limit: int | None = None,
               force: bool = False) -> dict:
    rows = read_csv("adjudication.csv")
    if not rows:
        raise SystemExit("no adjudication.csv; run `hybridrag gold merge` first")
    if not force and any(str(r.get("verdict", "")).strip() for r in read_csv("decisions.csv")):
        raise SystemExit("decisions.csv already has decisions; re-run with --force to overwrite")
    if only_disagreements:
        rows = [r for r in rows if str(r["needs_adjudication"]).lower() == "true"]
    if limit:
        rows = rows[:limit]
    entries = load_entries()
    by_id = {e["entry_id"]: e for e in entries}
    cache_dir = config.GOLD_CACHE / "adjudicator"
    cache_dir.mkdir(parents=True, exist_ok=True)
    client = _client()
    done = cached = 0
    progress.log(f"adjudicate: {len(rows)} rows with {config.GOLD_ADJUDICATOR_MODEL}")
    tracker = progress.bar(rows, len(rows), "adjudicate")
    for row in tracker:
        qid = row["qid"]
        cache = cache_dir / f"{qid}.json"
        if cache.exists():
            cached += 1
            tracker.set_postfix(done=done, cached=cached)
            continue
        prompt = (
            f"Question: {row['question']}\nSeed entries:\n{_context(_split_ids(row['seed_entry_ids']), by_id)}\n"
            f"Annotator A: {row['a_verdict']} | answer={row['a_answer']} | entries={row['a_entry_ids']} | hops={row['a_hops']}\n"
            f"Annotator B: {row['b_verdict']} | answer={row['b_answer']} | entries={row['b_entry_ids']} | hops={row['b_hops']}"
        )
        decision = _chat_json(client, config.GOLD_ADJUDICATOR_MODEL, prompt, ADJUDICATE_SYSTEM)
        decision["qid"] = qid
        cache.write_text(json.dumps(decision, ensure_ascii=False, indent=1), encoding="utf-8")
        done += 1
        tracker.set_postfix(done=done, cached=cached)
    decisions = []
    for row in rows:
        cache = cache_dir / f"{row['qid']}.json"
        if not cache.exists():
            continue
        data = json.loads(cache.read_text(encoding="utf-8"))
        decisions.append(_normalize_decision(row["qid"], data))
    path = write_csv("decisions.csv", decisions, DECISION_FIELDS)
    return {"adjudicated": done, "cached": cached, "rows": len(decisions),
            "model": config.GOLD_ADJUDICATOR_MODEL, "output": str(path)}


def _normalize_decision(qid: str, data: dict) -> dict:
    base = _normalize_annotation(qid, data)
    return {
        "qid": qid,
        "verdict": base["verdict"],
        "question": base["question"],
        "hops": base["hops"],
        "type": base["type"],
        "gold_answer": base["gold_answer"],
        "gold_entry_ids": base["gold_entry_ids"],
        "reason": str(data.get("reason", ""))[:500],
    }


# ---------------------------------------------------------------- finalize / kappa

def finalize() -> dict:
    rows = read_csv("adjudication.csv")
    decisions = {r["qid"]: r for r in read_csv("decisions.csv")}
    final: list[dict] = []
    for row in progress.bar(rows, len(rows), "finalize"):
        if str(row["needs_adjudication"]).lower() != "true":
            source = "agreed"
            chosen = {
                "verdict": row["a_verdict"] if row["a_verdict"] != "drop" else row["b_verdict"],
                "question": row["a_question"] or row["b_question"],
                "hops": row["a_hops"] or row["b_hops"],
                "type": row.get("type", "fact"),
                "gold_answer": row["a_answer"] or row["b_answer"],
                "gold_entry_ids": row["a_entry_ids"] or row["b_entry_ids"],
            }
        else:
            decision = decisions.get(row["qid"])
            if not decision or decision["verdict"] == "drop":
                continue
            source = "adjudicated"
            chosen = decision
        if chosen["verdict"] == "drop":
            continue
        final.append(
            {
                "qid": row["qid"],
                "question": chosen["question"],
                "hops": chosen["hops"],
                "type": chosen["type"],
                "gold_answer": chosen["gold_answer"],
                "gold_entry_ids": chosen["gold_entry_ids"],
                "source": source,
            }
        )
    path = write_csv("queries.csv", final, QUERY_FIELDS)
    hops = Counter(str(r["hops"]) for r in final)
    return {"queries": len(final), "by_hops": dict(hops), "output": str(path),
            "validation": validate(), "mix": mix_report(final)}


# ---------------------------------------------------------------- extraction gold (E6)

EXTRACTION_SHEET_FIELDS = ["entry_id", "kind", "subject", "relation", "object", "evidence", "notes"]
EXTRACTION_DIR = "extraction"


def extract_sheets(limit: int | None = None, force: bool = False) -> dict:
    """Blank gold-extraction sheet: one row per entry, annotators add triples."""
    entries = load_entries()
    rows = [
        {"entry_id": e["entry_id"], "kind": "", "subject": "", "relation": "", "object": "",
         "evidence": "", "notes": ""}
        for e in entries
    ]
    if limit:
        rows = rows[:limit]
    out_dir = config.GOLD / EXTRACTION_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "gold.csv"
    if path.exists() and not force:
        raise SystemExit(f"{path} exists; re-run with --force to overwrite")
    write_csv(str(path.relative_to(config.GOLD)), rows, EXTRACTION_SHEET_FIELDS)
    return {"entries": len(rows), "output": str(path), "guide": str(out_dir / "EXTRACTION_GUIDE.md")}


def check_extraction() -> dict:
    """Validate gold/extraction/gold.csv before scoring; never changes files."""
    entries = load_entries()
    known = set(relations.build_index(entries).values())
    rows = read_csv(f"{EXTRACTION_DIR}/gold.csv")
    filled = [r for r in rows if r.get("entry_id") and (r.get("subject") or r.get("relation"))]
    problems: Counter[str] = Counter()
    examples: list[dict] = []
    seen: set[tuple] = set()

    def flag(reason: str, row: dict) -> None:
        problems[reason] += 1
        if len(examples) < 10:
            examples.append({"reason": reason, "row": {k: row.get(k, "") for k in EXTRACTION_SHEET_FIELDS}})

    for row in filled:
        if row["entry_id"] not in known:
            flag("unknown entry_id", row)
        kind = (row.get("kind") or "relation").strip().lower()
        if kind not in {"entity", "relation"}:
            flag("kind must be entity or relation", row)
            continue
        if kind == "entity":
            if not row.get("subject"):
                flag("entity row without subject", row)
            continue
        if not row.get("subject") or not row.get("object"):
            flag("relation row without subject/object", row)
        elif row.get("relation") not in relations.LLM_RELATIONS:
            flag(f"relation not in enum: {row.get('relation')}", row)
        key = (row["entry_id"], kind, relations.normalize(row.get("subject", "")),
               row.get("relation", ""), relations.normalize(row.get("object", "")))
        if key in seen:
            flag("duplicate triple", row)
        seen.add(key)

    return {
        "rows": len(rows),
        "filled_rows": len(filled),
        "entries_covered": len({r["entry_id"] for r in filled}),
        "problems": dict(problems),
        "examples": examples,
        "ok": not problems,
    }


def score_extraction() -> dict:
    """E6: precision/recall/F1 of entity and relation extraction against the gold sheet."""
    entries = load_entries()
    index = relations.build_index(entries)
    known = set(index.values())
    gold_rows = [
        r for r in read_csv(f"{EXTRACTION_DIR}/gold.csv")
        if r.get("entry_id") in known and (r.get("subject") or r.get("relation"))
    ]
    if not gold_rows:
        raise SystemExit("gold/extraction/gold.csv has no filled rows; annotate it first")

    gold_entities: dict[str, set] = {}
    gold_triples: dict[str, set] = {}
    for row in gold_rows:
        entry_id = row["entry_id"]
        kind = (row.get("kind") or "relation").strip().lower()
        subject = relations.normalize(row.get("subject", ""))
        if kind == "entity":
            gold_entities.setdefault(entry_id, set()).add(subject)
        else:
            triple = (subject, row.get("relation", ""), relations.normalize(row.get("object", "")))
            gold_triples.setdefault(entry_id, set()).add(triple)
            gold_entities.setdefault(entry_id, set()).update({subject, triple[2]})

    per_entry: list[dict] = []
    models: Counter = Counter()
    rel_tp = rel_pred = rel_gold = 0
    ent_tp = ent_pred = ent_gold = 0
    per_relation: dict[str, dict[str, int]] = {}

    # Entity-only pages matter for entity P/R even when they hold no gold relation.
    for entry_id in sorted(set(gold_triples) | set(gold_entities)):
        triples = gold_triples.get(entry_id, set())
        cache = config.LLM_CACHE / f"{entry_id}.json"
        pred_triples: set = set()
        if cache.exists():
            cached = json.loads(cache.read_text(encoding="utf-8"))
            models[cached.get("model", "?")] += 1
            for rel in cached.get("relations", []):
                pred_triples.add((
                    relations.normalize(rel.get("subject", "")),
                    rel.get("relation", ""),
                    relations.normalize(rel.get("object", "")),
                ))
        pred_entities = {s for s, _, _ in pred_triples} | {o for _, _, o in pred_triples}

        hits = triples & pred_triples
        rel_tp += len(hits)
        rel_pred += len(pred_triples)
        rel_gold += len(triples)
        ent_gold_hits = gold_entities.get(entry_id, set()) & pred_entities
        ent_tp += len(ent_gold_hits)
        ent_pred += len(pred_entities)
        ent_gold += len(gold_entities.get(entry_id, set()))
        for _, label, _ in triples | pred_triples:
            bucket = per_relation.setdefault(label, {"tp": 0, "pred": 0, "gold": 0})
            bucket["gold"] += sum(1 for t in triples if t[1] == label)
            bucket["pred"] += sum(1 for t in pred_triples if t[1] == label)
            bucket["tp"] += sum(1 for t in hits if t[1] == label)
        per_entry.append({
            "entry_id": entry_id,
            "gold_relations": len(triples),
            "pred_relations": len(pred_triples),
            "relation_hits": len(hits),
            "gold_entities": len(gold_entities.get(entry_id, set())),
            "pred_entities": len(pred_entities),
            "entity_hits": len(ent_gold_hits),
        })

    def prf(tp: int, pred: int, gold: int) -> dict:
        precision = tp / pred if pred else 0.0
        recall = tp / gold if gold else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        return {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
                "tp": tp, "pred": pred, "gold": gold}

    summary = {
        "entries": len(per_entry),
        "models": dict(models),
        "relations": prf(rel_tp, rel_pred, rel_gold),
        "entities": prf(ent_tp, ent_pred, ent_gold),
        "per_relation": {
            label: prf(v["tp"], v["pred"], v["gold"])
            for label, v in sorted(per_relation.items())
        },
    }
    config.RESULTS.mkdir(parents=True, exist_ok=True)
    (config.RESULTS / "extraction.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in per_entry) + "\n", encoding="utf-8"
    )
    (config.RESULTS / "extraction.summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return {**summary, "output": str(config.RESULTS / "extraction.summary.json")}


def mix_report(rows: list[dict]) -> dict:
    """Compare the final buckets against the locked 33/33/22/12 target."""
    counts = {1: 0, 2: 0, 3: 0, "list": 0}
    for row in rows:
        if row.get("type") in LIST_TYPES:
            counts["list"] += 1
        else:
            try:
                hops = int(row.get("hops", 0))
            except (TypeError, ValueError):
                continue
            if hops in counts:
                counts[hops] += 1
    within = all(abs(counts[key] - target) <= TARGET_TOLERANCE
                 for key, target in TARGET_MIX.items())
    return {"counts": counts, "target": TARGET_MIX, "total": len(rows),
            "total_ok": len(rows) == sum(TARGET_MIX.values()), "within_tolerance": within}


def validate() -> dict:
    entries = load_entries()
    known = {entry["entry_id"] for entry in entries} | set(relations.build_index(entries).values())
    rows = read_csv("queries.csv") or read_csv("candidates.csv")
    unknown: Counter[str] = Counter()
    seen: set[str] = set()
    duplicates = 0
    for row in rows:
        for eid in _split_ids(row.get("gold_entry_ids", "")):
            if eid not in known:
                unknown[eid] += 1
        key = relations.normalize(row.get("question", ""))
        if key in seen:
            duplicates += 1
        seen.add(key)
    return {
        "rows": len(rows),
        "unknown_entry_ids": unknown.most_common(10),
        "duplicate_questions": duplicates,
    }


def report_kappa() -> dict:
    a_rows = {r["qid"]: r for r in read_csv("annotation_a.csv")}
    b_rows = {r["qid"]: r for r in read_csv("annotation_b.csv")}
    shared = sorted(set(a_rows) & set(b_rows))
    verdict_pairs = [(a_rows[q]["verdict"], b_rows[q]["verdict"]) for q in shared]
    hop_pairs = [(a_rows[q]["hops"], b_rows[q]["hops"]) for q in shared]
    return {
        "shared": len(shared),
        "kappa_verdict": kappa(verdict_pairs),
        "kappa_hops": kappa(hop_pairs),
        "verdict_agreement": round(
            sum(1 for a, b in verdict_pairs if a == b) / len(verdict_pairs), 3
        ) if verdict_pairs else 0,
    }
