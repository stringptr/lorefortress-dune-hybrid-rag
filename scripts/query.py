from __future__ import annotations

from .graph import run_query
from .vector import search

CANNED = [
    ("Who mentored Abulurd Harkonnen?", "abulurd-harkonnen"),
    ("What is the Atreides-Harkonnen feud?", "atreides-harkonnen-feud"),
    ("Why is Arrakis important?", "arrakis"),
    ("What happened at the Battle of Corrin?", "battle-of-corrin"),
    ("Who rules House Atreides?", "house-atreides"),
]

CARD_CHECKS = [
    (
        "abulurd card",
        "MATCH (e:Entry {entry_id:'abulurd-harkonnen'})-[:HAS_FACT]->(f:Fact) "
        "RETURN f.key AS key, f.value AS value ORDER BY key",
    ),
    (
        "abulurd semantic neighbours",
        "MATCH (e:Entry {entry_id:'abulurd-harkonnen'})-[r]->(t:Entry) "
        "RETURN type(r) AS relation, t.title AS target ORDER BY relation, target",
    ),
    (
        "house harkonnen members",
        "MATCH (p:Entry)-[:MEMBER_OF_HOUSE]->(h:Entry {entry_id:'house-harkonnen'}) "
        "RETURN p.title AS member ORDER BY member",
    ),
    (
        "abulurd to house atreides path",
        "MATCH (a:Entry {entry_id:'abulurd-harkonnen'}), (b:Entry {entry_id:'house-atreides'}), "
        "p=shortestPath((a)-[*..8]-(b)) "
        "RETURN [n IN nodes(p) | coalesce(n.title, n.name)] AS path",
    ),
]


def ask(text: str, top_k: int = 5, rerank: bool | None = None) -> list[dict]:
    """Semantic retrieval only; no answer generation (out of scope for v1)."""
    return search(text, top_k=top_k, rerank=rerank)


def verify() -> dict:
    return {
        "graph": {name: run_query(cypher) for name, cypher in CARD_CHECKS},
        "vector": {
            question: [hit["entry_id"] for hit in search(question, top_k=5)]
            for question, _ in CANNED
        },
    }
