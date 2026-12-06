from __future__ import annotations

from pathlib import Path

from neo4j import GraphDatabase
from qdrant_client import QdrantClient

from . import config, progress
from .parse import load_entries
from .relations import build_index, resolution_report


def _dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def stats() -> dict:
    progress.log("stats: reading parsed entries")
    entries = load_entries()
    index = build_index(entries)
    result = {
        "entries": len(entries),
        "entries_with_card": sum(1 for e in entries if e["has_card"]),
        "words": sum(e["word_count"] for e in entries),
        "bytes": {
            "raw": _dir_size(config.RAW),
            "parsed": _dir_size(config.PARSED),
            "llm_cache": _dir_size(config.LLM_CACHE),
        },
        "resolution": resolution_report(entries, index),
    }

    progress.log("stats: querying Neo4j")
    driver = GraphDatabase.driver(config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD))
    try:
        with driver.session() as session:
            result["nodes"] = {
                row["label"]: row["count"]
                for row in session.run(
                    "MATCH (n) RETURN coalesce(head(labels(n)), '?') AS label, count(*) AS count ORDER BY label"
                )
            }
            result["edges"] = {
                row["type"]: row["count"]
                for row in session.run(
                    "MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS count ORDER BY type"
                )
            }
            result["neo4j_store_bytes"] = _dir_size(config.ROOT / "volumes" / "neo4j_data")
    finally:
        driver.close()

    from .vector import current_collection

    client = QdrantClient(url=config.QDRANT_URL)
    progress.log("stats: counting Qdrant points")
    collection = current_collection()
    result["qdrant_collection"] = collection
    result["qdrant_points"] = client.count(collection).count
    # Full volumes accumulate every cached subset collection; the active one is the honest number.
    result["qdrant_store_bytes"] = _dir_size(config.ROOT / "volumes" / "qdrant_data")
    result["qdrant_active_bytes"] = _dir_size(
        config.ROOT / "volumes" / "qdrant_data" / "collections" / collection
    )
    return result
