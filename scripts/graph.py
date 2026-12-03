from __future__ import annotations

import hashlib
import json

from neo4j import GraphDatabase

from . import config, progress, relations
from .parse import load_entries

CONSTRAINTS = [
    "CREATE CONSTRAINT entry_id IF NOT EXISTS FOR (e:Entry) REQUIRE e.entry_id IS UNIQUE",
    "CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.entity_id IS UNIQUE",
    "CREATE CONSTRAINT category_name IF NOT EXISTS FOR (c:Category) REQUIRE c.name IS UNIQUE",
    "CREATE CONSTRAINT author_name IF NOT EXISTS FOR (a:Author) REQUIRE a.name IS UNIQUE",
    "CREATE CONSTRAINT source_name IF NOT EXISTS FOR (s:Source) REQUIRE s.name IS UNIQUE",
    "CREATE CONSTRAINT fact_id IF NOT EXISTS FOR (f:Fact) REQUIRE f.fact_id IS UNIQUE",
    "CREATE INDEX fact_key IF NOT EXISTS FOR (f:Fact) ON (f.key)",
]


def edge_id(*parts: object) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


def _batches(rows: list[dict], size: int = 1000):
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


def _write(session, query: str, rows: list[dict], desc: str = "write") -> None:
    batches = (len(rows) + 999) // 1000
    for batch in progress.bar(_batches(rows), batches, desc):
        session.run(query, rows=batch).consume()


def load_llm_edges(index: dict[str, str]) -> list[dict]:
    edges: list[dict] = []
    for path in sorted(config.LLM_CACHE.glob("*.json")):
        cached = json.loads(path.read_text(encoding="utf-8"))
        for rel in cached.get("relations", []):
            subject, obj = rel.get("subject", ""), rel.get("object", "")
            if not subject or not obj or rel.get("relation") not in relations.LLM_RELATIONS:
                continue
            src = index.get(relations.normalize(subject))
            dst = index.get(relations.normalize(obj))
            edges.append(
                {
                    "source": src or f"entity:{relations.normalize(subject)}",
                    "target": dst or f"entity:{relations.normalize(obj)}",
                    "source_name": subject,
                    "target_name": obj,
                    "label": rel["relation"],
                    "kind": "llm",
                    "confidence": float(rel.get("confidence", 0)),
                    "evidence": rel.get("evidence", ""),
                    "section": rel.get("section", ""),
                    "model": cached.get("model", ""),
                }
            )
    return edges


def load(limit: int | None = None, mode: str = "structured", reset: bool = False) -> dict:
    entries = load_entries(limit)
    progress.log(f"load: {len(entries)} entries, mode={mode}, reset={reset}")
    aliases = relations.load_aliases()
    index = relations.build_index(entries, aliases)
    alias_rows = [
        {
            "entity_id": relations.normalize(alias),
            "name": alias,
            "canonical": canonical,
            "eid": edge_id("ALIAS_OF", relations.normalize(alias), canonical),
        }
        for alias, canonical in aliases.items()
        if relations.normalize(alias)
    ]
    driver = GraphDatabase.driver(config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD))

    entry_rows = [
        {
            "entry_id": e["entry_id"],
            "title": e["title"],
            "subtitle": e["subtitle"],
            "description": e["description"],
            "url": e["url"],
            "published": e["published"],
            "modified": e["modified"],
            "has_card": e["has_card"],
            "word_count": e["word_count"],
        }
        for e in entries
    ]
    category_rows = [
        {"entry_id": e["entry_id"], "name": c}
        for e in entries
        for c in e["categories"]
        if c
    ]
    author_rows = [{"entry_id": e["entry_id"], "name": e["author"]} for e in entries if e["author"]]
    source_rows = [
        {"entry_id": e["entry_id"], "name": s["name"], "description": s["description"]}
        for e in entries
        for s in e["sources"]
        if s["name"]
    ]
    fact_rows = [
        {
            "entry_id": e["entry_id"],
            "fact_id": f"{relations.normalize(f['key'])}|{relations.normalize(f['value'])}",
            "key": f["key"],
            "value": f["value"],
            "ordinal": i,
        }
        for e in entries
        for i, f in enumerate(e["facts"])
    ]
    mention_counts: dict[tuple[str, str], int] = {}
    for e in entries:
        for target in e["prose_links"]:
            mention_counts[(e["entry_id"], target)] = mention_counts.get((e["entry_id"], target), 0) + 1
    mention_rows = [
        {"entry_id": s, "target": t, "count": c, "eid": edge_id("MENTIONS", s, t)}
        for (s, t), c in mention_counts.items()
        if t in index.values()
    ]
    related_rows = []
    for e in entries:
        for kind, targets in (("followed_from", e["followed_from"]), ("mentioned_in", e["mentioned_in"])):
            for target in targets:
                if target not in index.values():
                    continue
                related_rows.append(
                    {
                        "entry_id": e["entry_id"],
                        "target": target,
                        "kind": kind,
                        "eid": edge_id("RELATED_TO", e["entry_id"], target, kind),
                    }
                )

    semantic: list[dict] = []
    if mode in {"structured", "llm", "both"}:
        for entry in entries:
            semantic.extend(relations.card_relations(entry, index))
    if mode in {"llm", "both"}:
        semantic.extend(load_llm_edges(index))
    progress.log(f"load: {len(semantic)} semantic edges, {len(alias_rows)} aliases")

    try:
        with driver.session() as session:
            for statement in CONSTRAINTS:
                session.run(statement).consume()
            if reset:
                progress.log("load: deleting existing graph")
                session.run("MATCH (n) DETACH DELETE n").consume()

            _write(
                session,
                """
                UNWIND $rows AS row
                MERGE (e:Entry {entry_id: row.entry_id})
                SET e.title = row.title, e.subtitle = row.subtitle,
                    e.description = row.description, e.url = row.url,
                    e.published = row.published, e.modified = row.modified,
                    e.has_card = row.has_card, e.word_count = row.word_count
                """,
                entry_rows,
                "entries",
            )
            _write(
                session,
                """
                UNWIND $rows AS row
                MATCH (e:Entry {entry_id: row.entry_id})
                MERGE (c:Category {name: row.name})
                MERGE (e)-[:IN_CATEGORY]->(c)
                """,
                category_rows,
                "categories",
            )
            _write(
                session,
                """
                UNWIND $rows AS row
                MATCH (e:Entry {entry_id: row.entry_id})
                MERGE (a:Author {name: row.name})
                MERGE (e)-[:WRITTEN_BY]->(a)
                """,
                author_rows,
                "authors",
            )
            _write(
                session,
                """
                UNWIND $rows AS row
                MATCH (e:Entry {entry_id: row.entry_id})
                MERGE (s:Source {name: row.name})
                SET s.description = coalesce(row.description, s.description)
                MERGE (e)-[r:CITES {edge_id: row.edge_id}]->(s)
                """,
                [{**r, "edge_id": edge_id("CITES", r["entry_id"], r["name"])} for r in source_rows],
                "sources",
            )
            _write(
                session,
                """
                UNWIND $rows AS row
                MATCH (e:Entry {entry_id: row.entry_id})
                MERGE (f:Fact {fact_id: row.fact_id})
                SET f.key = row.key, f.value = row.value
                MERGE (e)-[r:HAS_FACT {key: row.key}]->(f)
                SET r.ordinal = row.ordinal
                """,
                fact_rows,
                "facts",
            )
            _write(
                session,
                """
                UNWIND $rows AS row
                MATCH (e:Entry {entry_id: row.entry_id})
                MATCH (t:Entry {entry_id: row.target})
                MERGE (e)-[r:MENTIONS {edge_id: row.eid}]->(t)
                SET r.count = row.count
                """,
                mention_rows,
                "mentions",
            )
            _write(
                session,
                """
                UNWIND $rows AS row
                MATCH (e:Entry {entry_id: row.entry_id})
                MATCH (t:Entry {entry_id: row.target})
                MERGE (e)-[r:RELATED_TO {edge_id: row.eid}]->(t)
                SET r.kind = row.kind
                """,
                related_rows,
                "related",
            )

            entity_rows = [
                {"entity_id": e["source"][7:], "name": e["source_name"]}
                for e in semantic
                if e["source"].startswith("entity:")
            ] + [
                {"entity_id": e["target"][7:], "name": e["target_name"]}
                for e in semantic
                if e["target"].startswith("entity:")
            ]
            if entity_rows:
                _write(
                    session,
                    "UNWIND $rows AS row MERGE (n:Entity {entity_id: row.entity_id}) SET n.name = row.name",
                    entity_rows,
                    "entities",
                )

            if alias_rows:
                _write(
                    session,
                    "UNWIND $rows AS row MERGE (n:Entity {entity_id: row.entity_id}) "
                    "SET n.name = row.name, n.source = 'manual'",
                    alias_rows,
                    "aliases",
                )
                _write(
                    session,
                    """
                    UNWIND $rows AS row
                    MATCH (a:Entity {entity_id: row.entity_id})
                    MATCH (b:Entry {entry_id: row.canonical})
                    MERGE (a)-[r:ALIAS_OF {edge_id: row.eid}]->(b)
                    SET r.kind = 'manual'
                    """,
                    alias_rows,
                    "alias-edges",
                )

            groups: dict[tuple[str, str, str], list[dict]] = {}
            for e in semantic:
                src = ("Entry", e["source"]) if not e["source"].startswith("entity:") else ("Entity", e["source"][7:])
                dst = ("Entry", e["target"]) if not e["target"].startswith("entity:") else ("Entity", e["target"][7:])
                groups.setdefault((e["label"], src[0], dst[0]), []).append(
                    {**e, "source_id": src[1], "target_id": dst[1],
                     "eid": edge_id(e["label"], src[1], dst[1], e["kind"], e.get("key", ""))}
                )
            for (label, src_label, dst_label), rows in groups.items():
                _write(
                    session,
                    f"""
                    UNWIND $rows AS row
                    MATCH (a:{src_label} {{{'entry_id' if src_label == 'Entry' else 'entity_id'}: row.source_id}})
                    MATCH (b:{dst_label} {{{'entry_id' if dst_label == 'Entry' else 'entity_id'}: row.target_id}})
                    MERGE (a)-[r:{label} {{edge_id: row.eid}}]->(b)
                    SET r.kind = row.kind, r.key = row.key, r.value = row.value,
                        r.confidence = row.confidence, r.evidence = row.evidence,
                        r.section = row.section, r.model = row.model
                    """,
                    rows,
                    f"edges {label}",
                )
    finally:
        driver.close()

    return {
        "entries": len(entry_rows),
        "categories": len({r["name"] for r in category_rows}),
        "authors": len({r["name"] for r in author_rows}),
        "sources": len({r["name"] for r in source_rows}),
        "facts": len(fact_rows),
        "mentions": len(mention_rows),
        "related": len(related_rows),
        "semantic_edges": len(semantic),
        "aliases": len(alias_rows),
        "mode": mode,
        "resolution": relations.resolution_report(entries, index),
    }


def run_query(cypher: str, limit: int = 20, params: dict | None = None) -> list[dict]:
    driver = GraphDatabase.driver(config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD))
    try:
        with driver.session() as session:
            return [dict(record) for record in session.run(cypher, {"limit": limit, **(params or {})})]
    finally:
        driver.close()
