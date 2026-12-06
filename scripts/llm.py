from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from openai import OpenAI

from . import config, progress, relations
from .parse import load_entries

SYSTEM_PROMPT = """You extract factual relations from a Dune lore encyclopedia entry.
Return JSON only, shaped {{"relations": [{{"subject": str, "relation": str, "object": str,
"evidence": str, "confidence": float, "section": str}}]}}.

Rules:
- subject and object are named entities (people, houses, planets, events, factions, things).
- relation MUST be one of: {relations}
- evidence MUST be ONE verbatim sentence copied from the entry text, at most 200 characters.
- confidence is 0.0-1.0; omit anything you cannot support with evidence.
- Keep relations explicit: no invented facts, no transitive guesses.
- Use compact JSON with no indentation or extra whitespace.
- Return at most 15 relations. Use an empty list when nothing is supported."""


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def build_messages(entry: dict) -> list[dict]:
    system = SYSTEM_PROMPT.format(relations=", ".join(relations.LLM_RELATIONS))
    text = entry["body_text"][:9000]
    user = f"Entry: {entry['title']}\nURL: {entry['url']}\n\nText:\n{text}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


def _strip_think(text: str | None) -> str:
    text = (text or "").strip()
    # A budget-cut response ends inside <think> with no closing tag; the whole content is reasoning.
    if text.startswith("<think>") and "</think>" not in text:
        return ""
    return THINK_RE.sub("", text).strip()


def _request(client: OpenAI, messages: list[dict], max_tokens: int):
    for kwargs in (
        {"response_format": {"type": "json_object"}, "extra_body": {"think": False}},
        {"response_format": {"type": "json_object"}},
        {},
    ):
        try:
            return client.chat.completions.create(
                model=config.ENRICH_MODEL, messages=messages, temperature=0, max_tokens=max_tokens, **kwargs
            )
        except Exception:  # noqa: BLE001 - older servers reject response_format/think
            continue
    raise RuntimeError("LLM endpoint rejected every request variant")


def _response_diag(response) -> dict:
    """Where did the tokens go? Recorded into the cache when a page yields nothing."""
    choice = response.choices[0]
    message = choice.message
    reasoning = getattr(message, "reasoning_content", None) or getattr(message, "thinking", None)
    usage = getattr(response, "usage", None)
    return {
        "finish_reason": getattr(choice, "finish_reason", None),
        "completion_tokens": getattr(usage, "completion_tokens", None) if usage else None,
        "reasoning_chars": len(reasoning) if isinstance(reasoning, str) else None,
        "raw_repr": repr(message.content)[:300],
    }


def _salvage_truncated(raw: str) -> dict:
    """Close a length-cut relations array at its last complete object."""
    cut = raw.rfind("}")
    if cut <= 0 or '"relations"' not in raw[:cut]:
        return {}
    try:
        parsed = json.loads(raw[: cut + 1] + "]}")
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def extract_relations(client: OpenAI, messages: list[dict], attempts: int = 2) -> tuple[dict, dict]:
    """One page of relations; retries when thinking consumed the response budget.

    Returns (payload, diagnostics) so callers can diagnose empty or unparseable output.
    """
    diag: dict = {}
    for _ in range(attempts):
        response = _request(client, messages, max_tokens=3000)
        diag = _response_diag(response)
        raw = _strip_think(response.choices[0].message.content)
        payload: dict = {}
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    payload = parsed
            except json.JSONDecodeError:
                pass
            if not payload.get("relations") and diag.get("finish_reason") == "length":
                payload = _salvage_truncated(raw)
        if raw:
            return payload, diag
    return {}, diag


def validate_relations(payload: dict, body_text: str) -> tuple[list[dict], list[dict]]:
    valid: list[dict] = []
    rejected: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    cleaned_body = _clean(body_text)
    items = payload.get("relations") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return [], [{"reason": "missing relations list", "item": payload}]

    for item in items:
        if not isinstance(item, dict):
            rejected.append({"reason": "not an object", "item": item})
            continue
        subject = _clean(item.get("subject", ""))
        relation = item.get("relation", "")
        obj = _clean(item.get("object", ""))
        evidence = _clean(item.get("evidence", ""))
        try:
            confidence = float(item.get("confidence", 0))
        except (TypeError, ValueError):
            confidence = 0.0

        if not subject or not obj:
            rejected.append({"reason": "empty subject/object", "item": item})
        elif relation not in relations.LLM_RELATIONS:
            rejected.append({"reason": f"relation not allowed: {relation}", "item": item})
        elif not evidence or evidence not in cleaned_body:
            rejected.append({"reason": "evidence not found in text", "item": item})
        elif (subject, relation, obj) in seen:
            # greedy decoding at temperature 0 repeats triples; the graph merges them anyway
            rejected.append({"reason": "duplicate triple", "item": item})
        else:
            seen.add((subject, relation, obj))
            valid.append(
                {
                    "subject": subject,
                    "relation": relation,
                    "object": obj,
                    "evidence": evidence,
                    "confidence": max(0.0, min(1.0, confidence)),
                    "section": _clean(item.get("section", "")),
                }
            )
    return valid, rejected


def enrich(limit: int | None = None, force: bool = False) -> dict:
    config.LLM_CACHE.mkdir(parents=True, exist_ok=True)
    entries = load_entries(limit)
    client = OpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY)

    processed = cached = 0
    total_valid = total_rejected = total_duplicates = 0
    progress.log(f"enrich: {len(entries)} entries with {config.ENRICH_MODEL}")
    tracker = progress.bar(entries, len(entries), "enrich")
    for entry in tracker:
        path = config.LLM_CACHE / f"{entry['entry_id']}.json"
        if path.exists() and not force:
            cached_page = json.loads(path.read_text(encoding="utf-8"))
            if cached_page.get("model") == config.ENRICH_MODEL:
                cached += 1
                tracker.set_postfix(done=processed, cached=cached)
                continue
            # a cache from another ENRICH_MODEL must not be reported as this model's output
            progress.log(
                f"enrich: {entry['entry_id']} cached by {cached_page.get('model')!r} "
                f"!= {config.ENRICH_MODEL!r}; re-extracting"
            )

        messages = build_messages(entry)
        payload, diag = extract_relations(client, messages)

        valid, rejected = validate_relations(payload, entry["body_text"])
        if not valid:
            rejected.append({"reason": "empty or unparseable model output", **diag})
        total_valid += len(valid)
        total_rejected += len(rejected)
        total_duplicates += sum(1 for r in rejected if r.get("reason") == "duplicate triple")
        path.write_text(
            json.dumps(
                {
                    "entry_id": entry["entry_id"],
                    "model": config.ENRICH_MODEL,
                    "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "relations": valid,
                    "rejected": rejected,
                },
                indent=1,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        processed += 1
        tracker.set_postfix(done=processed, cached=cached)

    checks = total_valid + total_rejected
    return {
        "entries": len(entries),
        "processed": processed,
        "cached": cached,
        "valid_triples": total_valid,
        "rejected_triples": total_rejected,
        "duplicate_triples": total_duplicates,
        "valid_rate": round(total_valid / checks, 3) if checks else 0,
        "cache": str(config.LLM_CACHE),
    }
