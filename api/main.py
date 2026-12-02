from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient

from scripts import config
from scripts.vector import search

app = FastAPI(title="Dune Lore Retrieval", version="0.1.0")


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=20)
    rerank: bool | None = None


class Hit(BaseModel):
    score: float
    rerank_score: float | None = None
    entry_id: str
    title: str
    section: str
    text: str
    url: str | None = None


class SearchResponse(BaseModel):
    query: str
    hits: list[Hit]


@app.get("/api/health")
def health() -> dict:
    try:
        count = QdrantClient(url=config.QDRANT_URL).count(config.QDRANT_COLLECTION).count
    except Exception as exc:  # noqa: BLE001 - status service, bukan traceback
        return {"ok": False, "error": str(exc), "collection": config.QDRANT_COLLECTION}
    return {
        "ok": True,
        "points": count,
        "collection": config.QDRANT_COLLECTION,
        "model": config.EMBED_MODEL,
    }


@app.post("/api/search", response_model=SearchResponse)
def search_endpoint(payload: SearchRequest) -> SearchResponse:
    try:
        hits = search(payload.query, top_k=payload.top_k, rerank=payload.rerank)
    except Exception as exc:  # noqa: BLE001 - Qdrant atau model bisa gagal kapan saja
        raise HTTPException(status_code=503, detail=f"Pencarian gagal: {exc}") from exc
    return SearchResponse(query=payload.query, hits=hits)
