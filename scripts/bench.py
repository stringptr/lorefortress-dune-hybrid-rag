"""Latency and growth benchmarks (E3, E4, E5)."""

from __future__ import annotations

import json
import time

from . import config, evaluate, generate, graph, progress, relations, retrieval, stats, vector
from .parse import load_entries


def _latency_ms(values: list[float]) -> dict:
    if not values:
        return {"n": 0, "p50_ms": None, "p95_ms": None}
    return {
        "n": len(values),
        "p50_ms": round(evaluate.percentile(values, 50) * 1000, 2),
        "p95_ms": round(evaluate.percentile(values, 95) * 1000, 2),
    }


def _queries_with_seeds(entries, queries) -> list[dict]:
    """Growth latency needs seeds present in the subset, else graph returns instantly."""
    index = relations.build_index(entries)
    matched = [q for q in queries if retrieval.link_query(q["question"], index)]
    return matched


# E3 default set: ten seed queries spanning hubs, planets, persons, a battle, and a
# multi-concept phrase, so latency is not read off a single popular entity.
TRAVERSE_QUERIES = (
    "House Atreides",
    "Arrakis",
    "Paul Atreides",
    "Bene Gesserit",
    "Alia Atreides",
    "Battle of Giedi Prime",
    "Caladan",
    "Abulurd Harkonnen",
    "Rayna Butler",
    "Ghola atau Axlotl tank",
)


def traverse(
    text: str | None = None,
    depths: tuple[int, ...] = (1, 2, 3),
    repeats: int = 5,
    top_k: int = 10,
) -> dict:
    """E3: Cypher-only latency per traversal depth, first call (cold) vs warm repeats.

    text=None runs the standard 10-query set. The loop is attempt-major (all queries
    per attempt before moving on) so every query sees the same plan-cache warmth;
    a query's cold is its attempt-0 sample. One driver is reused across all samples
    so "warm" measures Cypher, not connection setup.
    """
    entries = load_entries()
    index = relations.build_index(entries)
    queries = (text,) if text else TRAVERSE_QUERIES
    seeds_by_query = {q: retrieval.link_query(q, index) for q in queries}
    skipped = [{"query": q, "reason": "no seeds"} for q, s in seeds_by_query.items() if not s]
    run = [q for q in queries if seeds_by_query[q]]
    driver = retrieval.GraphDatabase.driver(
        config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD)
    )
    results = []
    try:
        for depth in depths:
            per_query: dict[str, dict] = {q: {"cold": None, "samples": []} for q in run}
            errors: list[str] = []
            for attempt in range(repeats + 1):
                for query in run:
                    started = time.perf_counter()
                    try:
                        _, ranked = retrieval.graph_entries(query, top_k, depth, index, driver=driver)
                    except Exception as exc:  # noqa: BLE001 - report an unreachable graph instead of crashing
                        errors.append(f"{query}: {type(exc).__name__}: {exc}")
                        continue
                    elapsed = time.perf_counter() - started
                    row = per_query[query]
                    if attempt == 0:
                        row["cold"] = elapsed
                        row["results"] = len(ranked)
                    else:
                        row["samples"].append(elapsed)
            query_rows = []
            all_samples: list[float] = []
            colds: list[float] = []
            for query in run:
                row = per_query[query]
                qrow = {
                    "query": query,
                    "seeds": seeds_by_query[query],
                    "results": row.get("results", 0),
                    "cold_ms": round(row["cold"] * 1000, 2) if row["cold"] else None,
                }
                qrow.update(_latency_ms(row["samples"]))
                query_rows.append(qrow)
                if row["cold"]:
                    colds.append(row["cold"])
                all_samples.extend(row["samples"])
            depth_row = {"depth": depth, "n": len(all_samples),
                         "cold_ms": round(evaluate.percentile(colds, 50) * 1000, 2) if colds else None}
            depth_row.update(_latency_ms(all_samples))
            depth_row["per_query"] = query_rows
            if errors:
                depth_row["errors"] = errors
            results.append(depth_row)
            progress.log(f"bench traverse: depth={depth} p50={depth_row['p50_ms']}ms ({len(run)} queries)")
    finally:
        driver.close()
    return {"queries": run, "skipped": skipped, "depths": results}


def stages(
    methods: tuple[str, ...] = ("vector", "graph", "bm25", "hybrid"),
    limit: int = 10,
    depth: int = 2,
    rerank: bool | None = None,
) -> dict:
    """E4: per-stage latency breakdown (retrieval stages plus generation) per method."""
    queries = evaluate.read_queries(limit)
    entries = load_entries()
    bm25 = retrieval.BM25(entries)
    # warm-up: one discarded retrieval+generation loads the embedding model, Qdrant,
    # and the Ollama model, so measured samples reflect steady state, not a cold
    # load landing entirely on the first method's first query (E4 fairness)
    if queries:
        warm = retrieval.retrieve(
            queries[0]["question"], method="hybrid", top_k=10, depth=depth,
            entries=entries, bm25=bm25,
        )
        generate.answer(queries[0]["question"], method="hybrid", retrieved=warm)
        progress.log("bench stages: warm-up done")
    report: dict = {}
    for method in methods:
        samples: dict[str, list[float]] = {}
        errors = 0
        tracker = progress.bar(queries, len(queries), f"bench-{method}")
        for row in tracker:
            retrieved = retrieval.retrieve(
                row["question"], method=method, top_k=10, depth=depth, rerank=rerank,
                entries=entries, bm25=bm25,
            )
            if retrieved.get("error"):
                errors += 1
                continue
            generated = generate.answer(row["question"], method=method, retrieved=retrieved)
            timings = {**retrieved.get("timings", {}), **generated.get("timings", {})}
            for stage, seconds in timings.items():
                samples.setdefault(stage, []).append(float(seconds))
            # E4 wants the retrieval pipeline separate from the LLM call
            retrieval_only = sum(seconds for stage, seconds in timings.items() if stage != "llm_s")
            samples.setdefault("retrieval_total_s", []).append(retrieval_only)
            samples.setdefault("total_s", []).append(sum(timings.values()))
        report[method] = {"errors": errors, "stages": {stage: _latency_ms(values)
                                                       for stage, values in samples.items()}}
        progress.log(f"bench stages: {method} done ({errors} errors)")
    return {"queries": len(queries), "rerank": bool(rerank), "methods": report}


def _growth_latency(entries, queries, bm25) -> dict:
    """E5 latency slice: retrieval-only p50/p95 for graph and hybrid on this subset."""
    if not queries:
        return {"note": "no usable queries; latency skipped"}
    report: dict = {}
    for method in ("graph", "hybrid"):
        # Warm the driver and retrieval path once, then discard it: without this the
        # first sample absorbs cold-start cost and inflates p95 on small subsets.
        try:
            retrieval.retrieve(
                queries[0]["question"], method=method, top_k=10, depth=2,
                entries=entries, bm25=bm25,
            )
        except Exception:
            pass
        samples: list[float] = []
        errors = 0
        for row in queries:
            started = time.perf_counter()
            retrieved = retrieval.retrieve(
                row["question"], method=method, top_k=10, depth=2,
                entries=entries, bm25=bm25,
            )
            elapsed = time.perf_counter() - started
            if retrieved.get("error"):
                errors += 1
                continue
            samples.append(elapsed)
        report[method] = {**_latency_ms(samples), "errors": errors}
    return report

def growth(subsets: tuple[int, ...] = (25, 50, 100), mode: str = "structured",
           latency_queries: int = 40) -> dict:
    """E5: rebuild graph and vectors per corpus subset, recording size and counts.

    Destructive: replaces the loaded graph and Qdrant collection at every step.
    `latency_queries` gold questions are filtered to those whose seeds exist in the
    smallest subset, so every subset measures the same query set and each one yields
    well above the 10-sample minimum the methodology promises.
    """
    all_entries = load_entries()
    queries: list[dict] = []
    try:
        queries = evaluate.read_queries(limit=latency_queries)
    except SystemExit:
        pass
    # One fixed query set for every subset: filtering per subset would change the
    # query composition alongside the data size, confounding the growth curve.
    smallest = all_entries[:max(1, round(len(all_entries) * sorted(subsets)[0] / 100))]
    latency_queries = _queries_with_seeds(smallest, queries)
    if not latency_queries:
        try:
            latency_queries = _queries_with_seeds(all_entries, evaluate.read_queries())
        except SystemExit:
            latency_queries = []
    snapshots = []
    for percent in sorted(subsets):
        limit = max(1, round(len(all_entries) * percent / 100))
        subset = all_entries[:limit]
        progress.log(f"bench growth: {percent}% ({limit} entries)")
        loaded = graph.load(limit=limit, mode=mode, reset=True)
        embedded = vector.embed(limit=limit)
        snapshot = stats.stats()
        snapshots.append(
            {
                "percent": percent,
                "entries": limit,
                "collection": embedded.get("collection"),
                "nodes": snapshot["nodes"],
                "edges": snapshot["edges"],
                "qdrant_points": snapshot["qdrant_points"],
                "bytes": {
                    # On-disk blocks, not apparent size: WAL and transaction files are
                    # sparse and preallocated, so st_size stays flat while data grows.
                    "neo4j_database": snapshot["neo4j_store_bytes"],
                    "neo4j_logical": snapshot["neo4j_logical_bytes"],
                    "neo4j_transactions": snapshot["neo4j_tx_bytes"],
                    "qdrant_segments": snapshot["qdrant_active_bytes"],
                    "qdrant_wal": snapshot["qdrant_wal_bytes"],
                    "qdrant_store_all_cached": snapshot["qdrant_store_bytes"],
                    "parsed": snapshot["bytes"]["parsed"],
                },
                "load": {
                    "entries": loaded.get("entries"),
                    "semantic_edges": loaded.get("semantic_edges"),
                    "mode": loaded.get("mode"),
                },
                "embed": embedded.get("points_in_collection"),
                "latency": _growth_latency(subset, latency_queries, retrieval.BM25(subset)),
            }
        )
    return {"subsets": snapshots, "final_state_percent": sorted(subsets)[-1]}


def save(report: dict, name: str) -> str:
    config.RESULTS.mkdir(parents=True, exist_ok=True)
    path = config.RESULTS / name
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return str(path)
