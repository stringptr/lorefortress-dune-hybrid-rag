"""Context-only answer generation (RAG) with a closed-book baseline (E2, E9)."""

from __future__ import annotations

import json
import re
import time

from openai import OpenAI

from . import config, progress, retrieval
from .vector import chunks_for_entries

# qwen3 thinks before answering; Ollama's OpenAI-compatible endpoint accepts "think": false.
THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)

RAG_SYSTEM = """You answer questions about the Dune universe using ONLY the numbered context.
Return JSON only, shaped {{"answer": str}}.
Rules:
- "answer" is one short sentence, in your own words.
- End "answer" with the entry title you used in parentheses.
- Never refer to a context entry by its number like [2]; name it by its title instead.
- If the context does not contain the answer, set "answer" to exactly: {no_context}
- Never add facts that are not in the context."""

CLOSED_BOOK_SYSTEM = """You answer questions about the Dune universe from your own knowledge.
Return JSON only, shaped {"answer": str}. "answer" is one short sentence.
Do not claim to have read any document."""

NO_CONTEXT = "I don't know from the given context."
MODES = ("rag", "closed-book")


def build_context(chunks: list[dict], max_chars: int = 6000, triples: list[dict] | None = None) -> str:
    blocks: list[str] = []
    used = 0
    for index, chunk in enumerate(chunks, 1):
        block = (
            f"[{index}] {chunk.get('title', chunk.get('entry_id', ''))} "
            f"({chunk.get('entry_id', '')}, {chunk.get('section', '')})\n{chunk.get('text', '')}"
        )
        if blocks and used + len(block) > max_chars:
            break
        blocks.append(block)
        used += len(block)
    if triples:
        blocks.append("Graph relations:\n" + _triple_lines(triples))
    return "\n\n".join(blocks)


def _triple_lines(triples: list[dict]) -> str:
    return "\n".join(
        f"- {t['subject']} -[{t['relation']}"
        + (f": {t['key']}" if t.get("key") else "")
        + f"]-> {t['target']}"
        for t in triples
    )


def _strip_think(text: str | None) -> str:
    text = (text or "").strip()
    # A budget-cut response ends inside <think> with no closing tag; the whole content is reasoning.
    if text.startswith("<think>") and "</think>" not in text:
        return ""
    return THINK_RE.sub("", text).strip()


def _parse_json(raw: str | None) -> dict:
    try:
        payload = json.loads(raw or "{}")
        return payload if isinstance(payload, dict) else {}
    except json.JSONDecodeError:
        return {}


def _chat(client: OpenAI, model: str, system: str, prompt: str, max_tokens: int = 800) -> str:
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt},
    ]
    for _ in range(2):
        # Ollama's /v1 endpoint accepts think:false; older servers reject unknown fields.
        try:
            response = client.chat.completions.create(
                model=model, messages=messages, temperature=0, max_tokens=max_tokens,
                response_format={"type": "json_object"}, extra_body={"think": False},
            )
        except Exception:  # noqa: BLE001 - endpoint may reject response_format or think
            try:
                response = client.chat.completions.create(
                    model=model, messages=messages, temperature=0, max_tokens=max_tokens,
                    response_format={"type": "json_object"},
                )
            except Exception:  # noqa: BLE001
                response = client.chat.completions.create(
                    model=model, messages=messages, temperature=0, max_tokens=max_tokens
                )
        raw = _strip_think(response.choices[0].message.content)
        if not raw:
            # Thinking models can spend the whole budget before emitting content.
            max_tokens *= 2
            continue
        payload = _parse_json(raw)
        if payload.get("answer"):
            return str(payload["answer"]).strip()
        return raw
    return ""


def generate(
    text: str,
    chunks: list[dict] | None = None,
    mode: str = "rag",
    client: OpenAI | None = None,
    model: str | None = None,
    max_chars: int = 6000,
    triples: list[dict] | None = None,
) -> dict:
    if mode not in MODES:
        raise SystemExit(f"--mode must be one of {', '.join(MODES)}")
    chunks = [] if mode == "closed-book" else (chunks or [])
    context = build_context(chunks, max_chars, triples)
    citations: list[str] = []
    for chunk in chunks:
        entry_id = chunk.get("entry_id", "")
        if entry_id and entry_id not in citations:
            citations.append(entry_id)

    if mode == "rag" and not context:
        return {
            "mode": mode,
            "answer": NO_CONTEXT,
            "citations": [],
            "contexts": [],
            "timings": {"llm_s": 0.0},
        }

    system = RAG_SYSTEM.format(no_context=NO_CONTEXT) if mode == "rag" else CLOSED_BOOK_SYSTEM
    prompt = f"Context:\n{context}\n\nQuestion: {text}" if mode == "rag" else f"Question: {text}"
    client = client or OpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY)
    started = time.perf_counter()
    answer = _chat(client, model or config.GENERATE_MODEL, system, prompt)
    return {
        "mode": mode,
        "answer": answer,
        "citations": citations,
        "contexts": [
            {
                "entry_id": chunk.get("entry_id", ""),
                "section": chunk.get("section", ""),
                "text": chunk.get("text", ""),
            }
            for chunk in chunks
        ]
        + ([{
            "entry_id": "graph-triples",
            "section": "graph",
            # RAGAS context metrics must see what the generator actually saw
            "text": _triple_lines(triples),
        }] if triples else []),
        "timings": {"llm_s": round(time.perf_counter() - started, 4)},
    }


def answer(
    text: str,
    method: str = "hybrid",
    mode: str = "rag",
    top_k: int = 10,
    depth: int = 2,
    rerank: bool | None = None,
    chunks_per_entry: int = 2,
    max_chars: int = 6000,
    entries: list[dict] | None = None,
    bm25=None,
    client: OpenAI | None = None,
    retrieved: dict | None = None,
    with_triples: bool = False,
) -> dict:
    if mode not in MODES:
        raise SystemExit(f"--mode must be one of {', '.join(MODES)}")
    result = {
        "query": text,
        "method": method,
        "mode": mode,
        "retrieved": [],
        "timings": {},
    }
    if mode == "closed-book":
        result.update(generate(text, mode=mode, client=client, max_chars=max_chars))
        return result

    progress.log(f"generate: retrieving with {method}")
    retrieved = retrieved or retrieval.retrieve(
        text, method=method, top_k=top_k, depth=depth, rerank=rerank, entries=entries, bm25=bm25
    )
    result["retrieved"] = [row["entry_id"] for row in retrieved.get("results", [])]
    result["timings"].update(retrieved.get("timings", {}))
    if retrieved.get("error"):
        result["error"] = retrieved["error"]
        result["answer"] = NO_CONTEXT
        result["citations"] = []
        result["contexts"] = []
        return result

    started = time.perf_counter()
    try:
        chunks = chunks_for_entries(result["retrieved"], per_entry=chunks_per_entry, query=text)
    except Exception as exc:  # noqa: BLE001 - report an unreachable vector store instead of crashing
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["answer"] = NO_CONTEXT
        result["citations"] = []
        result["contexts"] = []
        return result

    triples: list[dict] = []
    if with_triples:
        try:
            triples = retrieval.graph_triples(result["retrieved"], depth=depth)
        except Exception as exc:  # noqa: BLE001 - prose context still works without the graph
            result["triples_error"] = f"{type(exc).__name__}: {exc}"
    result["timings"]["context_s"] = round(time.perf_counter() - started, 4)

    generated = generate(text, chunks, mode=mode, client=client, max_chars=max_chars, triples=triples)
    llm_timings = generated.pop("timings", {})
    result.update(generated)
    result["timings"].update(llm_timings)
    return result
