from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from neo4j import GraphDatabase
from openai import OpenAI
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient

from scripts import config, generate, retrieval
from scripts import evaluate as evaluation
from scripts.graph import run_query
from scripts.vector import search

METHOD_PATTERN = "^(vector|graph|bm25|hybrid)$"
MODE_PATTERN = "^(rag|closed-book)$"

app = FastAPI(title="Dune Lore Retrieval", version="0.1.0")

_wiki_cache: dict = {"key": None, "entries": {}}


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


class Section(BaseModel):
    heading: str
    text: str


class Faq(BaseModel):
    question: str
    answer: str


class Source(BaseModel):
    name: str
    description: str | None = None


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
    tldr: str | None = None
    sections: list[Section] = []
    faq: list[Faq] = []
    sources: list[Source] = []
    body_available: bool = False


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


class GraphNode(BaseModel):
    id: str
    title: str
    category: str | None = None
    degree: int = 0


class GraphEdge(BaseModel):
    source: str
    target: str
    type: str
    kind: str | None = None
    count: int | None = None


class GraphResponse(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    truncated: bool = False


class AskRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    method: str = Field(default="hybrid", pattern=METHOD_PATTERN)
    mode: str = Field(default="rag", pattern=MODE_PATTERN)
    top_k: int = Field(default=10, ge=1, le=20)
    depth: int = Field(default=2, ge=1, le=3)
    rerank: bool | None = None


class RetrievedEntry(BaseModel):
    rank: int
    entry_id: str
    title: str


class ContextChunk(BaseModel):
    entry_id: str
    section: str
    text: str


class AskResponse(BaseModel):
    query: str
    method: str
    mode: str
    answer: str
    citations: list[RetrievedEntry]
    retrieved: list[RetrievedEntry]
    contexts: list[ContextChunk]
    timings: dict[str, float]
    error: str | None = None


class AskGoldQuery(BaseModel):
    qid: str
    question: str
    hops: str
    type: str


class EvaluateRequest(BaseModel):
    method: str = Field(default="hybrid", pattern=METHOD_PATTERN)
    limit: int = Field(default=10, ge=1, le=94)
    hop: int | None = Field(default=None, ge=1, le=3)
    depth: int = Field(default=2, ge=1, le=3)
    rerank: bool | None = None
    generate: bool = False
    judge: bool = False


class EvaluateResponse(BaseModel):
    method: str
    queries: int
    summary: dict
    records: list[dict]
    output: str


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

GRAPH_NODES_QUERY = """
MATCH (e:Entry)
WHERE $category = '' OR (e)-[:IN_CATEGORY]->(:Category {name: $category})
OPTIONAL MATCH (e)-[r]-(:Entry)
WITH e, count(r) AS degree
ORDER BY degree DESC, e.title
LIMIT $limit
OPTIONAL MATCH (e)-[:IN_CATEGORY]->(c:Category)
WITH e, degree, head(collect(DISTINCT c.name)) AS category
RETURN e.entry_id AS id, e.title AS title, degree, category
"""

ENTRY_EDGE_TYPES = (
    "MENTIONS|RELATED_TO|HAS_FATHER|HAS_MOTHER|HAS_GRANDFATHER|HAS_GRANDMOTHER|"
    "HAS_MENTOR|MEMBER_OF_HOUSE|HAS_ENEMY|LOCATED_IN|PART_OF_SYSTEM|RULED|FOUNDED|"
    "LED|HAS_SPECIES|ALLY_OF|CHILD_OF|SIBLING_OF|KILLED_BY|PARTICIPATED_IN|OCCURRED_AT"
)

GRAPH_EGO_QUERY = """
MATCH (s:Entry {{entry_id: $seed}})
MATCH (s)-[:{types}*0..{depth}]-(n:Entry)
WHERE $category = '' OR (n)-[:IN_CATEGORY]->(:Category {{name: $category}})
WITH DISTINCT n
OPTIONAL MATCH (n)-[r]-(:Entry)
WITH n, count(r) AS degree
ORDER BY degree DESC, n.title
LIMIT $limit
OPTIONAL MATCH (n)-[:IN_CATEGORY]->(c:Category)
WITH n, degree, head(collect(DISTINCT c.name)) AS category
RETURN n.entry_id AS id, n.title AS title, degree, category
"""

GRAPH_EDGES_QUERY = """
MATCH (a:Entry)-[r]->(b:Entry)
WHERE a.entry_id IN $ids AND b.entry_id IN $ids
RETURN a.entry_id AS source, b.entry_id AS target, type(r) AS type,
       r.kind AS kind, r.count AS count
"""


def load_wiki(entry_id: str) -> dict:
    """Prose lives only in the parsed JSONL, not in Neo4j."""
    path = config.PARSED / "entries.jsonl"
    empty = {
        "body_available": False,
        "tldr": None,
        "sections": [],
        "faq": [],
        "sources": [],
    }
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return empty

    if _wiki_cache["key"] != (str(path), mtime):
        rows = [
            json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
        ]
        _wiki_cache.update(key=(str(path), mtime), entries={row["entry_id"]: row for row in rows})

    row = _wiki_cache["entries"].get(entry_id)
    if row is None:
        return empty
    return {
        "body_available": True,
        "tldr": row.get("tldr") or None,
        "sections": row.get("sections") or [],
        "faq": row.get("faq") or [],
        "sources": row.get("sources") or [],
    }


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
        **load_wiki(entry_id),
    }


def list_entries(q: str = "", category: str = "", limit: int = 60, offset: int = 0) -> dict:
    params = {"q": q, "category": category}
    total = run_query(COUNT_ENTRIES_QUERY, params=params)[0]["total"]
    entries = run_query(ENTRIES_QUERY, limit=limit, params={**params, "offset": offset})
    return {"total": total, "entries": entries}


def check_qdrant() -> dict:
    try:
        client = QdrantClient(url=config.QDRANT_URL, timeout=2.0)
        return {
            "ok": True,
            "points": client.count(config.QDRANT_COLLECTION).count,
            "collection": config.QDRANT_COLLECTION,
        }
    except Exception as exc:  # noqa: BLE001 - status service
        return {"ok": False, "error": str(exc), "collection": config.QDRANT_COLLECTION}


def check_neo4j() -> dict:
    driver = GraphDatabase.driver(
        config.NEO4J_URI,
        auth=(config.NEO4J_USER, config.NEO4J_PASSWORD),
        connection_timeout=2.0,
        connection_acquisition_timeout=2.0,
    )
    try:
        with driver.session() as session:
            session.run("RETURN 1 AS ok").consume()
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001 - status service
        return {"ok": False, "error": str(exc)}
    finally:
        driver.close()


def check_llm() -> dict:
    try:
        client = OpenAI(
            base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY, timeout=2.0
        )
        client.models.list()
        return {"ok": True, "model": config.LLM_MODEL}
    except Exception as exc:  # noqa: BLE001 - status service
        return {"ok": False, "error": str(exc), "model": config.LLM_MODEL}


@app.get("/api/health")
def health() -> dict:
    services = {
        "qdrant": check_qdrant(),
        "neo4j": check_neo4j(),
        "llm": check_llm(),
    }
    qdrant = services["qdrant"]
    return {
        "ok": all(service["ok"] for service in services.values()),
        "points": qdrant.get("points"),
        "collection": qdrant.get("collection", config.QDRANT_COLLECTION),
        "model": config.EMBED_MODEL,
        "error": qdrant.get("error"),
        "services": services,
    }


@app.post("/api/search", response_model=SearchResponse)
def search_endpoint(payload: SearchRequest) -> SearchResponse:
    try:
        hits = search(payload.query, top_k=payload.top_k, rerank=payload.rerank)
    except Exception as exc:  # noqa: BLE001 - Qdrant atau model bisa gagal kapan saja
        raise HTTPException(status_code=503, detail=f"Pencarian gagal: {exc}") from exc
    return SearchResponse(query=payload.query, hits=hits)


def _retrieved_rows(retrieved: dict | None) -> list[RetrievedEntry]:
    return [
        RetrievedEntry(rank=row["rank"], entry_id=row["entry_id"], title=row["title"])
        for row in (retrieved or {}).get("results", [])
    ]


@app.post("/api/ask", response_model=AskResponse)
def ask_endpoint(payload: AskRequest) -> AskResponse:
    retrieved = None
    if payload.mode == "rag":
        try:
            retrieved = retrieval.retrieve(
                payload.query,
                method=payload.method,
                top_k=payload.top_k,
                depth=payload.depth,
                rerank=payload.rerank,
            )
        except Exception as exc:  # noqa: BLE001 - Qdrant atau Neo4j bisa mati kapan saja
            raise HTTPException(status_code=503, detail=f"Retrieval gagal: {exc}") from exc

    try:
        result = generate.answer(
            payload.query,
            method=payload.method,
            mode=payload.mode,
            top_k=payload.top_k,
            depth=payload.depth,
            rerank=payload.rerank,
            retrieved=retrieved,
        )
    except Exception as exc:  # noqa: BLE001 - endpoint LLM bisa menolak atau mati
        raise HTTPException(status_code=503, detail=f"Jawaban gagal dibuat: {exc}") from exc

    rows = _retrieved_rows(retrieved)
    by_id = {row.entry_id: row for row in rows}
    citations = [
        by_id.get(entry_id, RetrievedEntry(rank=0, entry_id=entry_id, title=entry_id))
        for entry_id in result.get("citations", [])
    ]
    return AskResponse(
        query=payload.query,
        method=payload.method,
        mode=payload.mode,
        answer=result.get("answer", ""),
        citations=citations,
        retrieved=rows,
        contexts=result.get("contexts", []),
        timings=result.get("timings", {}),
        error=result.get("error"),
    )


@app.get("/api/gold/queries", response_model=list[AskGoldQuery])
def gold_queries_endpoint() -> list[AskGoldQuery]:
    try:
        rows = evaluation.read_queries()
    except SystemExit as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return [
        AskGoldQuery(
            qid=row["qid"],
            question=row["question"],
            hops=str(row.get("hops", "")),
            type=row.get("type", ""),
        )
        for row in rows
    ]


@app.post("/api/evaluate", response_model=EvaluateResponse)
def evaluate_endpoint(payload: EvaluateRequest) -> EvaluateResponse:
    output = f"ui-{payload.method}-{int(time.time() * 1000)}.jsonl"
    try:
        report = evaluation.evaluate(
            method=payload.method,
            limit=payload.limit,
            hop=payload.hop,
            depth=payload.depth,
            rerank=payload.rerank,
            generate_answers=payload.generate,
            judge=payload.judge,
            output=output,
        )
    except SystemExit as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - retrieval atau LLM bisa gagal kapan saja
        raise HTTPException(status_code=503, detail=f"Evaluasi gagal: {exc}") from exc

    path = Path(report["output"])
    records = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    return EvaluateResponse(
        method=report["method"],
        queries=report["queries"],
        summary=report["summary"],
        records=records,
        output=str(path),
    )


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


@app.get("/api/graph", response_model=GraphResponse)
def graph_endpoint(
    seed: str = "",
    depth: int = Query(default=1, ge=1, le=2),
    limit: int = Query(default=150, ge=10, le=10000),
    category: str = "",
) -> GraphResponse:
    try:
        if seed:
            query = GRAPH_EGO_QUERY.format(depth=depth, types=ENTRY_EDGE_TYPES)
            nodes = run_query(query, limit=limit + 1, params={"seed": seed, "category": category})
        else:
            nodes = run_query(
                GRAPH_NODES_QUERY, limit=limit + 1, params={"category": category}
            )
        truncated = len(nodes) > limit
        nodes = nodes[:limit]
        ids = [node["id"] for node in nodes]
        edges = run_query(GRAPH_EDGES_QUERY, params={"ids": ids}) if ids else []
    except Exception as exc:  # noqa: BLE001 - Neo4j bisa mati kapan saja
        raise HTTPException(status_code=503, detail=f"Graph tidak bisa dibaca: {exc}") from exc
    return GraphResponse(
        nodes=[GraphNode(**node) for node in nodes],
        edges=[GraphEdge(**edge) for edge in edges],
        truncated=truncated,
    )
