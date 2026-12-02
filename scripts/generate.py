"""Context-only answer generation (RAG) with a closed-book baseline (E2, E9)."""

from __future__ import annotations

import re
import time

from openai import OpenAI

from . import config, progress, retrieval
from .vector import chunks_for_entries

# qwen3 spends the whole token budget on <think> unless disabled; /no_think is its soft switch.
THINK_SUFFIX = "\n/no_think"
THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)

RAG_SYSTEM = """You answer questions about the Dune universe using ONLY the numbered context.
Rules:
- Answer in one short sentence, in your own words.
- End with the entry title you used in parentheses.
- If the context does not contain the answer, reply exactly: {no_context}
- Never add facts that are not in the context."""

CLOSED_BOOK_SYSTEM = """You answer questions about the Dune universe from your own knowledge.
Answer in one short sentence. Do not claim to have read any document."""

NO_CONTEXT = "I don't know from the given context."
MODES = ("rag", "closed-book")


def build_context(chunks: list[dict], max_chars: int = 6000) -> str:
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
    return "\n\n".join(blocks)


def _strip_think(text: str | None) -> str:
    text = (text or "").strip()
    # A budget-cut response ends inside <think> with no closing tag; the whole content is reasoning.
    if text.startswith("<think>") and "</think>" not in text:
        return ""
    return THINK_RE.sub("", text).strip()


def _chat(client: OpenAI, model: str, system: str, prompt: str, max_tokens: int = 300) -> str:
    messages = [
        {"role": "system", "content": system + THINK_SUFFIX},
        {"role": "user", "content": prompt},
    ]
    for _ in range(2):
        response = client.chat.completions.create(
            model=model, messages=messages, temperature=0, max_tokens=max_tokens
        )
        answer = _strip_think(response.choices[0].message.content)
        if answer:
            return answer
    return ""


def generate(
    text: str,
    chunks: list[dict] | None = None,
    mode: str = "rag",
    client: OpenAI | None = None,
    model: str | None = None,
    max_chars: int = 6000,
) -> dict:
    if mode not in MODES:
        raise SystemExit(f"--mode must be one of {', '.join(MODES)}")
    chunks = [] if mode == "closed-book" else (chunks or [])
    context = build_context(chunks, max_chars)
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
    answer = _chat(client, model or config.LLM_MODEL, system, prompt)
    return {
        "mode": mode,
        "answer": answer,
        "citations": citations,
        "contexts": [
            {"entry_id": chunk.get("entry_id", ""), "section": chunk.get("section", "")}
            for chunk in chunks
        ],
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
        chunks = chunks_for_entries(result["retrieved"], per_entry=chunks_per_entry)
    except Exception as exc:  # noqa: BLE001 - report an unreachable vector store instead of crashing
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["answer"] = NO_CONTEXT
        result["citations"] = []
        result["contexts"] = []
        return result
    result["timings"]["context_s"] = round(time.perf_counter() - started, 4)

    generated = generate(text, chunks, mode=mode, client=client, max_chars=max_chars)
    llm_timings = generated.pop("timings", {})
    result.update(generated)
    result["timings"].update(llm_timings)
    return result
