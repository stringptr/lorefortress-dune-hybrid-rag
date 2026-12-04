from __future__ import annotations

import uuid
from functools import lru_cache

from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, FieldCondition, Filter, MatchAny, PointStruct, VectorParams

from . import config, progress
from .parse import chunk_text, load_entries


@lru_cache(maxsize=1)
def embedding_model() -> TextEmbedding:
    return TextEmbedding(model_name=config.EMBED_MODEL)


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
    chunks: list[dict] = []
    tracker = progress.bar(entries, len(entries), "chunk")
    for entry in tracker:
        for index, chunk in enumerate(build_chunks(entry, chunk_target, chunk_overlap)):
            chunk["chunk_id"] = f"{entry['entry_id']}:{index}"
            chunks.append(chunk)
        tracker.set_postfix(chunks=len(chunks))
    progress.log(f"embed: {len(chunks)} chunks from {len(entries)} entries")

    client = QdrantClient(url=config.QDRANT_URL)
    progress.log(f"embed: loading {config.EMBED_MODEL}")
    model = embedding_model()
    dim = len(next(iter(model.embed(["dimension probe"]))))
    progress.log(f"embed: dim={dim}, collection={config.QDRANT_COLLECTION}")
    ensure_collection(client, config.QDRANT_COLLECTION, dim, recreate)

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
        client.upsert(config.QDRANT_COLLECTION, points=points[offset : offset + 256], wait=True)

    return {
        "entries": len(entries),
        "chunks": len(chunks),
        "points_in_collection": client.count(config.QDRANT_COLLECTION).count,
        "collection": config.QDRANT_COLLECTION,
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
        model = TextEmbedding(model_name=config.EMBED_MODEL)
        vector = next(iter(model.embed([query]))).tolist()
        chunks: list[dict] = []
        for entry_id in entry_ids:
            single = Filter(must=[FieldCondition(key="entry_id", match=MatchAny(any=[entry_id]))])
            points = client.query_points(
                config.QDRANT_COLLECTION, query=vector, query_filter=single, limit=per_entry
            ).points
            chunks.extend(point.payload for point in points)
        return chunks

    records, _ = client.scroll(
        config.QDRANT_COLLECTION,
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
    model = embedding_model()
    vector = next(iter(model.embed([text]))).tolist()

    candidates = max(top_k * 4, 20) if use_rerank else top_k
    hits = client.query_points(config.QDRANT_COLLECTION, query=vector, limit=candidates).points
    rows = [
        {
            "score": round(hit.score, 4),
            "entry_id": hit.payload["entry_id"],
            "title": hit.payload["title"],
            "section": hit.payload["section"],
            "text": hit.payload["text"],
            "url": hit.payload["url"],
        }
        for hit in hits
    ]

    if use_rerank and rows:
        progress.log(f"vector: reranking {len(rows)} candidates with {config.RERANK_MODEL}")
        encoder = TextCrossEncoder(model_name=config.RERANK_MODEL)
        scores = list(encoder.rerank(text, [row["text"] for row in rows]))
        for row, score in zip(rows, scores):
            row["rerank_score"] = round(float(score), 4)
        rows.sort(key=lambda row: -row["rerank_score"])
        rows = rows[:top_k]

    return rows
