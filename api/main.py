from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient

from scripts import config
from scripts.graph import run_query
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


class Fact(BaseModel):
    key: str
    value: str


class Relation(BaseModel):
    relation: str
    title: str
    entry_id: str
    is_entry: bool
    kind: str | None = None
    count: int | None = None


class EntryDetail(BaseModel):
    entry_id: str
    title: str
    subtitle: str | None = None
    description: str | None = None
    url: str | None = None
    word_count: int | None = None
    has_card: bool | None = None
    categories: list[str]
    authors: list[str]
    facts: list[Fact]
    outgoing: list[Relation]
    incoming: list[Relation]


class EntrySummary(BaseModel):
    entry_id: str
    title: str
    subtitle: str | None = None
    categories: list[str]


class CategorySummary(BaseModel):
    name: str
    count: int


class EntryList(BaseModel):
    total: int
    entries: list[EntrySummary]


ENTRY_QUERY = """
MATCH (e:Entry {entry_id: $entry_id})
OPTIONAL MATCH (e)-[:IN_CATEGORY]->(c:Category)
OPTIONAL MATCH (e)-[:WRITTEN_BY]->(a:Author)
RETURN e.title AS title, e.subtitle AS subtitle, e.description AS description,
       e.url AS url, e.word_count AS word_count, e.has_card AS has_card,
       collect(DISTINCT c.name) AS categories,
       collect(DISTINCT a.name) AS authors
"""

FACTS_QUERY = """
MATCH (e:Entry {entry_id: $entry_id})-[r:HAS_FACT]->(f:Fact)
RETURN f.key AS key, f.value AS value
ORDER BY r.ordinal
"""

OUTGOING_QUERY = """
MATCH (e:Entry {entry_id: $entry_id})-[r]->(t)
WHERE t:Entry OR t:Entity
RETURN type(r) AS relation, coalesce(t.title, t.name) AS title,
       coalesce(t.entry_id, t.entity_id) AS entry_id, t:Entry AS is_entry,
       r.kind AS kind, r.count AS count
ORDER BY relation, title
LIMIT $limit
"""

INCOMING_QUERY = """
MATCH (s:Entry)-[r]->(e:Entry {entry_id: $entry_id})
RETURN type(r) AS relation, s.title AS title, s.entry_id AS entry_id,
       true AS is_entry, r.kind AS kind, r.count AS count
ORDER BY relation, title
LIMIT $limit
"""

ENTRIES_QUERY = """
MATCH (e:Entry)
OPTIONAL MATCH (e)-[:IN_CATEGORY]->(c:Category)
WITH e, collect(DISTINCT c.name) AS categories
WHERE ($q = '' OR toLower(e.title) CONTAINS toLower($q))
  AND ($category = '' OR $category IN categories)
RETURN e.entry_id AS entry_id, e.title AS title, e.subtitle AS subtitle, categories
ORDER BY e.title
SKIP $offset
LIMIT $limit
"""

COUNT_ENTRIES_QUERY = """
MATCH (e:Entry)
OPTIONAL MATCH (e)-[:IN_CATEGORY]->(c:Category)
WITH e, collect(DISTINCT c.name) AS categories
WHERE ($q = '' OR toLower(e.title) CONTAINS toLower($q))
  AND ($category = '' OR $category IN categories)
RETURN count(e) AS total
"""

CATEGORIES_QUERY = """
MATCH (e:Entry)-[:IN_CATEGORY]->(c:Category)
RETURN c.name AS name, count(e) AS count
ORDER BY count DESC, name
"""


def load_entry_detail(entry_id: str, limit: int = 50) -> dict | None:
    rows = run_query(ENTRY_QUERY, params={"entry_id": entry_id})
    if not rows:
        return None
    return {
        "entry_id": entry_id,
        **rows[0],
        "facts": run_query(FACTS_QUERY, params={"entry_id": entry_id}),
        "outgoing": run_query(OUTGOING_QUERY, limit=limit, params={"entry_id": entry_id}),
        "incoming": run_query(INCOMING_QUERY, limit=limit, params={"entry_id": entry_id}),
    }


def list_entries(q: str = "", category: str = "", limit: int = 60, offset: int = 0) -> dict:
    params = {"q": q, "category": category}
    total = run_query(COUNT_ENTRIES_QUERY, params=params)[0]["total"]
    entries = run_query(ENTRIES_QUERY, limit=limit, params={**params, "offset": offset})
    return {"total": total, "entries": entries}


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


@app.get("/api/entry/{entry_id}", response_model=EntryDetail)
def entry_endpoint(entry_id: str) -> EntryDetail:
    try:
        detail = load_entry_detail(entry_id)
    except Exception as exc:  # noqa: BLE001 - Neo4j bisa mati kapan saja
        raise HTTPException(status_code=503, detail=f"Graph tidak bisa dibaca: {exc}") from exc
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Entri {entry_id!r} tidak ditemukan")
    return EntryDetail(**detail)


@app.get("/api/entries", response_model=EntryList)
def entries_endpoint(
    q: str = "",
    category: str = "",
    limit: int = Query(default=60, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> EntryList:
    try:
        page = list_entries(q=q, category=category, limit=limit, offset=offset)
    except Exception as exc:  # noqa: BLE001 - Neo4j bisa mati kapan saja
        raise HTTPException(status_code=503, detail=f"Graph tidak bisa dibaca: {exc}") from exc
    return EntryList(**page)


@app.get("/api/categories", response_model=list[CategorySummary])
def categories_endpoint() -> list[CategorySummary]:
    try:
        rows = run_query(CATEGORIES_QUERY)
    except Exception as exc:  # noqa: BLE001 - Neo4j bisa mati kapan saja
        raise HTTPException(status_code=503, detail=f"Graph tidak bisa dibaca: {exc}") from exc
    return [CategorySummary(**row) for row in rows]
