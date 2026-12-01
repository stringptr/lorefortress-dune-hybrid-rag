from __future__ import annotations

import uuid

from fastembed import TextEmbedding
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from . import config
from .parse import chunk_text, load_entries


def build_chunks(entry: dict) -> list[dict]:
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
        for piece in chunk_text(text, target=700):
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


def embed(limit: int | None = None, recreate: bool = False) -> dict:
    entries = load_entries(limit)
    chunks: list[dict] = []
    for entry in entries:
        for index, chunk in enumerate(build_chunks(entry)):
            chunk["chunk_id"] = f"{entry['entry_id']}:{index}"
            chunks.append(chunk)

    client = QdrantClient(url=config.QDRANT_URL)
    model = TextEmbedding(model_name=config.EMBED_MODEL)
    dim = len(next(iter(model.embed(["dimension probe"]))))

    existing = {c.name for c in client.get_collections().collections}
    if config.QDRANT_COLLECTION in existing:
        current = client.get_collection(config.QDRANT_COLLECTION).config.params.vectors.size
        if recreate:
            client.delete_collection(config.QDRANT_COLLECTION)
            existing.discard(config.QDRANT_COLLECTION)
        elif current != dim:
            raise SystemExit(
                f"collection {config.QDRANT_COLLECTION!r} is {current}-d but "
                f"{config.EMBED_MODEL} produces {dim}-d vectors; re-run with --recreate"
            )
    if config.QDRANT_COLLECTION not in existing:
        client.create_collection(
            config.QDRANT_COLLECTION,
            vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
        )

    points: list[PointStruct] = []
    for offset in range(0, len(chunks), 64):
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
    for offset in range(0, len(points), 256):
        client.upsert(config.QDRANT_COLLECTION, points=points[offset : offset + 256], wait=True)

    return {
        "entries": len(entries),
        "chunks": len(chunks),
        "points_in_collection": client.count(config.QDRANT_COLLECTION).count,
        "collection": config.QDRANT_COLLECTION,
        "dim": dim,
        "model": config.EMBED_MODEL,
    }


def search(text: str, top_k: int = 5) -> list[dict]:
    client = QdrantClient(url=config.QDRANT_URL)
    model = TextEmbedding(model_name=config.EMBED_MODEL)
    vector = next(iter(model.embed([text]))).tolist()
    hits = client.query_points(config.QDRANT_COLLECTION, query=vector, limit=top_k).points
    return [
        {
            "score": round(hit.score, 4),
            "entry_id": hit.payload["entry_id"],
            "title": hit.payload["title"],
            "section": hit.payload["section"],
            "text": hit.payload["text"][:240],
        }
        for hit in hits
    ]
