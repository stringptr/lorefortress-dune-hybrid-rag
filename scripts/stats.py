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


def _disk_size(path: Path) -> int:
    """On-disk bytes, ignoring sparse holes that preallocation creates.

    st_size counts allocated-but-empty blocks (a Qdrant WAL or Neo4j transaction
    log can report hundreds of MB while using a few MB), so growth experiments
    must use st_blocks for a number that follows the data.
    """
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_blocks * 512
    return sum(f.stat().st_blocks * 512 for f in path.rglob("*") if f.is_file())


def _neo4j_logical_bytes(session) -> int:
    """Payload bytes of every node and relationship, independent of store high-water.

    Neo4j never shrinks its store files when nodes are deleted, so a rebuild at a
    smaller subset inherits the previous run's size. Summing labels, property keys,
    values, and relationship types follows the data itself.
    """
    total = 0
    for row in session.run("MATCH (n) RETURN labels(n) AS labels, properties(n) AS props"):
        total += len("|".join(row["labels"]))
        total += sum(len(key) + len(str(value)) for key, value in row["props"].items())
    for row in session.run("MATCH ()-[r]->() RETURN type(r) AS type, properties(r) AS props"):
        total += len(row["type"])
        total += sum(len(key) + len(str(value)) for key, value in row["props"].items())
    return total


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
            result["neo4j_store_bytes"] = _disk_size(config.ROOT / "volumes" / "neo4j_data" / "databases")
            result["neo4j_tx_bytes"] = _disk_size(config.ROOT / "volumes" / "neo4j_data" / "transactions")
            result["neo4j_logical_bytes"] = _neo4j_logical_bytes(session)
    finally:
        driver.close()

    from .vector import current_collection

    client = QdrantClient(url=config.QDRANT_URL)
    progress.log("stats: counting Qdrant points")
    collection = current_collection()
    result["qdrant_collection"] = collection
    result["qdrant_points"] = client.count(collection).count
    # Whole store grows with every cached subset; the active collection is the honest
    # per-subset number. Both use on-disk blocks: st_size counts sparse preallocation.
    collection_dir = config.ROOT / "volumes" / "qdrant_data" / "collections" / collection
    result["qdrant_store_bytes"] = _disk_size(config.ROOT / "volumes" / "qdrant_data")
    result["qdrant_active_bytes"] = sum(
        _disk_size(path) for path in collection_dir.glob("*/segments")
    )
    result["qdrant_wal_bytes"] = sum(
        _disk_size(path) for path in collection_dir.glob("*/wal")
    )
    return result
