from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, FieldCondition, Filter, MatchAny, PointStruct, VectorParams

from . import config, progress
from .parse import chunk_text, load_entries

# Model load costs ~0.5-0.7 s per instantiation; caching makes per-query latency
# reflect the actual search, not startup (E1/E4/E5 fairness).
_EMBED_MODEL = None
_RERANKER = None


def _get_embed_model():
    global _EMBED_MODEL
    if _EMBED_MODEL is None:
        progress.log(f"vector: loading {config.EMBED_MODEL}")
        _EMBED_MODEL = TextEmbedding(model_name=config.EMBED_MODEL)
    return _EMBED_MODEL


def _get_reranker():
    global _RERANKER
    if _RERANKER is None:
        progress.log(f"vector: loading reranker {config.RERANK_MODEL}")
        _RERANKER = TextCrossEncoder(model_name=config.RERANK_MODEL)
    return _RERANKER


# Singletons live for the process lifetime: changing EMBED_MODEL needs a restart.
def reset_models() -> None:
    global _EMBED_MODEL, _RERANKER
    _EMBED_MODEL = None
    _RERANKER = None


def _state_path():
    return config.DATA / "embed_state.json"


def _load_state() -> dict:
    path = _state_path()
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_state(state: dict) -> None:
    config.DATA.mkdir(parents=True, exist_ok=True)
    _state_path().write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def current_collection() -> str:
    """The collection retrieval should read: embed state if present, else the base name."""
    return _load_state().get("collection") or config.QDRANT_COLLECTION


def _corpus_hash(entries: list[dict]) -> str:
    """Any add/remove/modify of the embedded subset changes this hash."""
    parts = [f"{e['entry_id']}|{e.get('modified', '')}|{e.get('word_count', 0)}" for e in entries]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def embed_signature(
    entries: list[dict],
    limit: int | None,
    target: int,
    overlap: int,
    model: str,
) -> str:
    corpus_hash = _corpus_hash(entries)
    key = "|".join([model, str(target), str(overlap), str(limit or "all"), corpus_hash])
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]


def list_collections() -> dict:
    client = QdrantClient(url=config.QDRANT_URL)
    base = config.QDRANT_COLLECTION
    active = current_collection()
    rows = []
    for c in client.get_collections().collections:
        if c.name == base or c.name.startswith(f"{base}-"):
            rows.append(
                {"collection": c.name, "points": client.count(c.name).count, "active": c.name == active}
            )
    return {"base": base, "active": active, "collections": sorted(rows, key=lambda r: r["collection"])}


def use_collection(name: str) -> dict:
    client = QdrantClient(url=config.QDRANT_URL)
    existing = {c.name for c in client.get_collections().collections}
    for candidate in (name, f"{config.QDRANT_COLLECTION}-{name}"):
        if candidate in existing:
            state = _load_state()
            state["collection"] = candidate
            _write_state(state)
            return {"active": candidate, "points": client.count(candidate).count}
    raise SystemExit(f"unknown collection {name!r}; run `hybridrag embed-list`")


def build_chunks(
    entry: dict,
    target: int | None = None,
    overlap: int | None = None,
) -> list[dict]:
    target = config.CHUNK_TARGET if target is None else target
    overlap = config.CHUNK_OVERLAP if overlap is None else overlap

    segments: list[tuple[str, str]] = []
    if entry.get("lead"):
        segments.append(("lead", entry["lead"]))
    if entry.get("tldr"):
        segments.append(("tldr", entry["tldr"]))
    segments.extend((s["heading"] or "body", s["text"]) for s in entry.get("sections", []) if s["text"])
    if entry.get("faq"):
        segments.append(("faq", "\n".join(f"{f['question']} {f['answer']}" for f in entry["faq"])))

    chunks: list[dict] = []
    for section, text in segments:
        for piece in chunk_text(text, target=target, overlap=overlap):
            chunks.append(
                {
                    "entry_id": entry["entry_id"],
                    "title": entry["title"],
                    "section": section,
                    "text": piece,
                    "url": entry["url"],
                }
            )
    return chunks


def ensure_collection(client, name: str, dim: int, recreate: bool) -> None:
    existing = {c.name for c in client.get_collections().collections}
    if name in existing:
        current = client.get_collection(name).config.params.vectors.size
        if recreate:
            client.delete_collection(name)
        elif current != dim:
            raise SystemExit(
                f"collection {name!r} is {current}-d but the model produces {dim}-d vectors; "
                "re-run with --recreate"
            )
        else:
            return
    client.create_collection(
        name, vectors_config=VectorParams(size=dim, distance=Distance.COSINE)
    )


def embed(
    limit: int | None = None,
    recreate: bool = False,
    chunk_target: int | None = None,
    chunk_overlap: int | None = None,
) -> dict:
    entries = load_entries(limit)
    target = chunk_target if chunk_target is not None else config.CHUNK_TARGET
    overlap = chunk_overlap if chunk_overlap is not None else config.CHUNK_OVERLAP
    corpus_hash = _corpus_hash(entries)
    signature = embed_signature(entries, limit, target, overlap, config.EMBED_MODEL)
    collection = f"{config.QDRANT_COLLECTION}-{signature}"

    client = QdrantClient(url=config.QDRANT_URL)
    existing = {c.name for c in client.get_collections().collections}
    if collection in existing and not recreate:
        points = client.count(collection).count
        if points:
            progress.log(f"embed: cache hit {collection} ({points} points) - skipping build")
            state = {
                "signature": signature,
                "collection": collection,
                "points": points,
                "model": config.EMBED_MODEL,
                "chunk_target": target,
                "chunk_overlap": overlap,
                "limit": limit,
                "corpus_hash": corpus_hash,
            }
            _write_state(state)
            return {
                "cached": True,
                "entries": len(entries),
                "signature": signature,
                "collection": collection,
                "points_in_collection": points,
                "model": config.EMBED_MODEL,
                "chunk_target": target,
                "chunk_overlap": overlap,
            }
        # an empty leftover from a dead run is not a cache
        client.delete_collection(collection)

    chunks: list[dict] = []
    tracker = progress.bar(entries, len(entries), "chunk")
    for entry in tracker:
        for index, chunk in enumerate(build_chunks(entry, target, overlap)):
            chunk["chunk_id"] = f"{entry['entry_id']}:{index}"
            chunks.append(chunk)
        tracker.set_postfix(chunks=len(chunks))
    progress.log(f"embed: {len(chunks)} chunks from {len(entries)} entries")

    model = _get_embed_model()
    dim = len(next(iter(model.embed(["dimension probe"]))))
    progress.log(f"embed: dim={dim}, collection={collection}")
    ensure_collection(client, collection, dim, recreate)

    points: list[PointStruct] = []
    batches = (len(chunks) + 63) // 64
    tracker = progress.bar(range(0, len(chunks), 64), batches, "embed")
    for offset in tracker:
        batch = chunks[offset : offset + 64]
        vectors = list(model.embed([c["text"] for c in batch]))
        points.extend(
            PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, c["chunk_id"])),
                vector=vector.tolist(),
                payload=c,
            )
            for c, vector in zip(batch, vectors)
        )
        tracker.set_postfix(chunks=len(points))
    upserts = (len(points) + 255) // 256
    for offset in progress.bar(range(0, len(points), 256), upserts, "upsert"):
        client.upsert(collection, points=points[offset : offset + 256], wait=True)

    state = {
        "signature": signature,
        "collection": collection,
        "points": len(points),
        "model": config.EMBED_MODEL,
        "chunk_target": target,
        "chunk_overlap": overlap,
        "limit": limit,
        "corpus_hash": corpus_hash,
    }
    _write_state(state)

    return {
        "entries": len(entries),
        "chunks": len(chunks),
        "points_in_collection": client.count(collection).count,
        "signature": signature,
        "collection": collection,
        "cached": False,
        "dim": dim,
        "model": config.EMBED_MODEL,
        "chunk_target": chunk_target if chunk_target is not None else config.CHUNK_TARGET,
        "chunk_overlap": chunk_overlap if chunk_overlap is not None else config.CHUNK_OVERLAP,
    }


def chunks_for_entries(entry_ids: list[str], per_entry: int = 2, query: str | None = None) -> list[dict]:
    """Graph-to-chunk bridge: fetch chunks for ranked entry ids.

    With `query`, each entry contributes its most relevant chunks (per-entry ANN search);
    without it, scroll order (arbitrary) is used.
    """
    if not entry_ids or per_entry <= 0:
        return []
    client = QdrantClient(url=config.QDRANT_URL)
    if query:
        model = _get_embed_model()
        vector = next(iter(model.embed([query]))).tolist()
        chunks: list[dict] = []
        for entry_id in entry_ids:
            single = Filter(must=[FieldCondition(key="entry_id", match=MatchAny(any=[entry_id]))])
            points = client.query_points(
                current_collection(), query=vector, query_filter=single, limit=per_entry
            ).points
            chunks.extend(point.payload for point in points)
        return chunks

    records, _ = client.scroll(
        current_collection(),
        scroll_filter=Filter(must=[FieldCondition(key="entry_id", match=MatchAny(any=entry_ids))]),
        limit=len(entry_ids) * per_entry,
        with_payload=True,
    )
    grouped: dict[str, list[dict]] = {}
    for record in records:
        payload = record.payload
        grouped.setdefault(payload["entry_id"], []).append(payload)
    return [
        chunk
        for entry_id in entry_ids
        for chunk in grouped.get(entry_id, [])[:per_entry]
    ]


def search(text: str, top_k: int = 5, rerank: bool | None = None) -> list[dict]:
    use_rerank = config.RERANK_ENABLED if rerank is None else rerank
    client = QdrantClient(url=config.QDRANT_URL)
    model = _get_embed_model()
    vector = next(iter(model.embed([text]))).tolist()

    candidates = max(top_k * 4, 20) if use_rerank else top_k
    hits = client.query_points(current_collection(), query=vector, limit=candidates).points
    rows = [
        {
            "score": round(hit.score, 4),
            "entry_id": hit.payload["entry_id"],
            "title": hit.payload["title"],
            "section": hit.payload["section"],
            "text": hit.payload["text"],
        }
        for hit in hits
    ]

    if use_rerank and rows:
        progress.log(f"vector: reranking {len(rows)} candidates with {config.RERANK_MODEL}")
        encoder = _get_reranker()
        scores = list(encoder.rerank(text, [row["text"] for row in rows]))
        for row, score in zip(rows, scores):
            row["rerank_score"] = round(float(score), 4)
        rows.sort(key=lambda row: -row["rerank_score"])
        rows = rows[:top_k]

    for row in rows:
        row["text"] = row["text"][:240]
    return rows
