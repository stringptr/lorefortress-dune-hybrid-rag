"""Retrievers (vector, graph, BM25, hybrid RRF) over the local stores."""

from __future__ import annotations

import math
import re
import time
from collections import Counter

from neo4j import GraphDatabase

from . import config, progress, relations
from .parse import load_entries
from .vector import search as vector_search

RRF_K = 60
TOKEN_RE = re.compile(r"[a-z0-9']+")
METHODS = ("vector", "graph", "bm25", "hybrid")

_DRIVER = None


def _get_driver():
    # Driver construction is lazy but each fresh instance pays a Bolt handshake on
    # its first query; one process-lifetime driver keeps E4/E5 latency Cypher-only.
    global _DRIVER
    if _DRIVER is None:
        _DRIVER = GraphDatabase.driver(config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD))
    return _DRIVER


def reset_driver() -> None:
    global _DRIVER
    if _DRIVER is not None:
        try:
            _DRIVER.close()
        except Exception:  # noqa: BLE001 - shutdown is best-effort
            pass
    _DRIVER = None
# Traversal must stay inside Entry nodes: Fact/Category/Author/Source hubs otherwise
# connect unrelated entries (a Category link alone reaches every same-category page).
ENTRY_ONLY_PATH_FILTER = "all(n IN nodes(p) WHERE n:Entry)"
# graph_triples additionally allows Entity as the final node so LLM edges to unresolved
# entities surface in the context (coalesced name), but interior nodes stay Entry:
# an unresolved hub (entity:human, 61 HAS_SPECIES) would otherwise bridge entries.
ENTITY_ENDPOINT_PATH_FILTER = (
    "all(n IN nodes(p) WHERE n:Entry OR n:Entity) "
    "AND all(n IN nodes(p)[0..-2] WHERE n:Entry)"
)


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall((text or "").lower())


def link_query(text: str, index: dict[str, str]) -> list[str]:
    """Entry ids whose title/alias appears as a whole phrase in the query."""
    query = relations.normalize(text)
    matches = [
        (len(name), entry_id)
        for name, entry_id in index.items()
        if name and re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", query)
    ]
    matches.sort(reverse=True)
    found: list[str] = []
    for _, entry_id in matches:
        if entry_id not in found:
            found.append(entry_id)
    return found


def rrf(rankings: list[list[str]], k: int = RRF_K, weights: list[float] | None = None) -> list[str]:
    """Reciprocal rank fusion; deterministic ties by entry id.

    `weights` scales each ranking's contribution (weighted-fusion ablation, E8).
    """
    scores: Counter[str] = Counter()
    for index, ranking in enumerate(rankings):
        weight = weights[index] if weights else 1.0
        for rank, item in enumerate(ranking, 1):
            scores[item] += weight / (k + rank)
    return [item for item, _ in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))]


class BM25:
    """Small in-memory BM25 over entry text; build once, reuse per query."""

    def __init__(self, entries: list[dict], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.ids: list[str] = []
        self.term_freqs: list[Counter[str]] = []
        self.lengths: list[int] = []
        self.df: Counter[str] = Counter()
        self.title_norm: list[str] = []
        for entry in entries:
            text = " ".join(
                part for part in (
                    entry.get("lead", ""),
                    entry.get("tldr") or "",
                    entry.get("body_text", ""),
                ) if part
            )
            # Title repeated as a weak field boost so exact-title pages rank first.
            tokens = tokenize(entry.get("title", "") * 3) + tokenize(text)
            counts = Counter(tokens)
            self.ids.append(entry["entry_id"])
            self.title_norm.append(relations.normalize(entry.get("title", "")))
            self.term_freqs.append(counts)
            self.lengths.append(len(tokens))
            self.df.update(counts.keys())
        self.avg_len = sum(self.lengths) / len(self.lengths) if self.lengths else 0

    def search(self, text: str, top_k: int = 10) -> list[str]:
        terms = tokenize(text)
        total = len(self.ids)
        scores: dict[str, float] = {}
        for term in terms:
            df = self.df.get(term, 0)
            if not df:
                continue
            idf = math.log(1 + (total - df + 0.5) / (df + 0.5))
            for i, counts in enumerate(self.term_freqs):
                freq = counts.get(term, 0)
                if not freq:
                    continue
                norm = self.k1 * (1 - self.b + self.b * self.lengths[i] / (self.avg_len or 1))
                scores[self.ids[i]] = scores.get(self.ids[i], 0) + idf * freq * (self.k1 + 1) / (freq + norm)
        # A mentioned title is a strong signal when the corpus idf is flat.
        query = relations.normalize(text)
        boost = max(scores.values(), default=1.0)
        for i, title in enumerate(self.title_norm):
            if title and title in query:
                scores[self.ids[i]] = scores.get(self.ids[i], 0) + boost
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        return [entry_id for entry_id, _ in ranked[:top_k]]


def vector_entries(text: str, top_k: int = 10, rerank: bool | None = None) -> list[str]:
    hits = vector_search(text, top_k=max(top_k * 3, top_k), rerank=rerank)
    found: list[str] = []
    for hit in hits:
        if hit["entry_id"] not in found:
            found.append(hit["entry_id"])
    return found[:top_k]


def _rank_graph_results(seeds: list[str], rows: list[dict], top_k: int) -> list[str]:
    """Seeds are distance-0 hits; neighbours follow by distance then entry id."""
    distances: dict[str, int] = {seed: 0 for seed in seeds}
    for row in rows:
        entry_id, distance = row["entry_id"], row["distance"]
        if entry_id not in distances or distance < distances[entry_id]:
            distances[entry_id] = distance
    ordered = sorted(distances.items(), key=lambda kv: (kv[1], kv[0]))
    return [entry_id for entry_id, _ in ordered[:top_k]]


def graph_entries(
    text: str,
    top_k: int = 10,
    depth: int = 2,
    index: dict[str, str] | None = None,
    driver=None,
) -> tuple[list[str], list[str]]:
    """Entity-linked k-hop traversal; returns (seeds, ranked entry ids).

    Pass `driver` to reuse one connection across calls (bench traverse measures
    Cypher latency, not per-call connection setup); by default the shared
    process-lifetime driver is used.
    """
    if index is None:
        index = relations.build_index(load_entries())
    seeds = link_query(text, index)
    if not seeds:
        return [], []
    depth = max(1, min(int(depth), 3))
    # Interior nodes must be Entry: unresolved Entity hubs would connect unrelated entries.
    cypher = f"""
        MATCH (s:Entry) WHERE s.entry_id IN $seeds
        OPTIONAL MATCH p=(s)-[*1..{depth}]-(t:Entry)
        WHERE {ENTRY_ONLY_PATH_FILTER}
        WITH s, t, length(p) AS hops
        WITH coalesce(t, s) AS node, min(coalesce(hops, 0)) AS distance
        RETURN node.entry_id AS entry_id, distance
        ORDER BY distance, entry_id
        LIMIT $limit
    """
    if driver is None:
        driver = _get_driver()
    with driver.session() as session:
        rows = [dict(record) for record in session.run(cypher, seeds=seeds, limit=top_k)]
    return seeds, _rank_graph_results(seeds, rows, top_k)


def graph_triples(entry_ids: list[str], depth: int = 2, limit: int = 60) -> list[dict]:
    """Edges reachable from retrieved entries: the graph's answer surface for path questions."""
    if not entry_ids:
        return []
    depth = max(1, min(int(depth), 3))
    cypher = f"""
        MATCH p=(s:Entry)-[*1..{depth}]-(t:Entry)
        WHERE s.entry_id IN $seeds
          AND {ENTITY_ENDPOINT_PATH_FILTER}
        UNWIND [i IN range(0, size(relationships(p)) - 1) |
            {{subject: coalesce(nodes(p)[i].title, nodes(p)[i].name),
              relation: type(relationships(p)[i]),
              key: coalesce(relationships(p)[i].key, ''),
              target: coalesce(nodes(p)[i+1].title, nodes(p)[i+1].name)}}
        ] AS triple
        RETURN DISTINCT triple.subject AS subject, triple.relation AS relation,
               triple.key AS key, triple.target AS target
        LIMIT $limit
    """
    driver = _get_driver()
    with driver.session() as session:
        return [dict(row) for row in session.run(cypher, seeds=entry_ids, limit=limit)]


def retrieve(
    text: str,
    method: str = "hybrid",
    top_k: int = 10,
    depth: int = 2,
    rerank: bool | None = None,
    entries: list[dict] | None = None,
    bm25: BM25 | None = None,
) -> dict:
    if method not in METHODS:
        raise SystemExit(f"--method must be one of {', '.join(METHODS)}")
    entries = entries if entries is not None else load_entries()
    titles = {e["entry_id"]: e["title"] for e in entries}
    seeds: list[str] = []
    error = ""
    timings: dict[str, float] = {}
    progress.log(f"retrieve: method={method} top_k={top_k} depth={depth}")
    try:
        if method == "vector":
            started = time.perf_counter()
            ranked = vector_entries(text, top_k, rerank)
            timings["vector_s"] = round(time.perf_counter() - started, 4)
            progress.log(f"retrieve: vector -> {len(ranked)} entries")
        elif method == "graph":
            index = relations.build_index(entries)
            started = time.perf_counter()
            seeds, ranked = graph_entries(text, top_k, depth, index)
            timings["graph_s"] = round(time.perf_counter() - started, 4)
            progress.log(f"retrieve: graph seeds={len(seeds)} -> {len(ranked)} entries")
        elif method == "bm25":
            started = time.perf_counter()
            bm25 = bm25 or BM25(entries)
            ranked = bm25.search(text, top_k)
            timings["bm25_s"] = round(time.perf_counter() - started, 4)
            progress.log(f"retrieve: bm25 -> {len(ranked)} entries")
        else:
            index = relations.build_index(entries)
            started = time.perf_counter()
            seeds, graph_ranked = graph_entries(text, top_k, depth, index)
            timings["graph_s"] = round(time.perf_counter() - started, 4)
            started = time.perf_counter()
            vector_ranked = vector_entries(text, top_k, rerank)
            timings["vector_s"] = round(time.perf_counter() - started, 4)
            progress.log(
                f"retrieve: vector={len(vector_ranked)} graph={len(graph_ranked)} seeds={len(seeds)}"
            )
            started = time.perf_counter()
            ranked = rrf([vector_ranked, graph_ranked],
                         weights=[1.0, config.HYBRID_GRAPH_WEIGHT])[:top_k]
            timings["fusion_s"] = round(time.perf_counter() - started, 4)
            progress.log(f"retrieve: fused -> {len(ranked)} entries")
    except Exception as exc:  # noqa: BLE001 - report an unreachable store instead of crashing
        ranked, error = [], f"{type(exc).__name__}: {exc}"
        progress.log(f"retrieve: error {error}")
    return {
        "method": method,
        "query": text,
        "seeds": seeds,
        "timings": timings,
        "results": [
            {"rank": rank, "entry_id": entry_id, "title": titles.get(entry_id, entry_id)}
            for rank, entry_id in enumerate(ranked, 1)
        ],
        **({"error": error} if error else {}),
    }
