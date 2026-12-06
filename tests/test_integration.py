import socket

import pytest

from scripts import config
from scripts.graph import run_query

pytestmark = pytest.mark.integration


def _up(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


@pytest.mark.skipif(not _up(7687), reason="Neo4j not reachable on 7687")
def test_neo4j_entry_count():
    rows = run_query("MATCH (e:Entry) RETURN count(e) AS entries")
    assert rows[0]["entries"] > 0


@pytest.mark.skipif(not _up(7687), reason="Neo4j not reachable on 7687")
def test_abulurd_has_father_fact():
    rows = run_query(
        "MATCH (e:Entry {entry_id:'abulurd-harkonnen'})-[:HAS_FACT]->(f:Fact {key:'Father'}) "
        "RETURN f.value AS value"
    )
    assert rows and "Quentin Butler" in rows[0]["value"]


@pytest.mark.skipif(not _up(6333), reason="Qdrant not reachable on 6333")
def test_qdrant_collection_populated():
    from qdrant_client import QdrantClient

    from scripts import vector

    client = QdrantClient(url=config.QDRANT_URL)
    # embed() builds <prefix>-<signature> collections; count the active one
    assert client.count(vector.current_collection()).count > 0
