from __future__ import annotations

import argparse
import json

from . import graph, llm, parse, scrape, stats, vector
from .query import ask, verify


def _print(payload: dict | list) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="hybridrag", description="Dune lore graph + vector pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("scrape", "download entry pages into data/raw"),
        ("parse", "extract JSON-LD card, prose, and links into data/parsed"),
        ("embed", "chunk and embed entries into Qdrant"),
        ("enrich", "extract prose relations with the configured LLM"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--limit", type=int, default=None)

    scrape_p = sub.choices["scrape"]
    scrape_p.add_argument("--delay", type=float, default=0.3)

    embed_p = sub.choices["embed"]
    embed_p.add_argument("--recreate", action="store_true", help="drop and rebuild the Qdrant collection")
    embed_p.add_argument("--chunk-target", type=int, default=None, help="chunk size in characters")
    embed_p.add_argument("--chunk-overlap", type=int, default=None, help="overlap between chunks in characters")

    enrich_p = sub.choices["enrich"]
    enrich_p.add_argument("--force", action="store_true", help="ignore the per-page cache")

    load_p = sub.add_parser("load", help="load the graph into Neo4j")
    load_p.add_argument("--limit", type=int, default=None)
    load_p.add_argument("--relations", choices=["structured", "llm", "both"], default="structured")
    load_p.add_argument("--reset", action="store_true", help="delete all nodes before loading")

    ask_p = sub.add_parser("ask", help="semantic search over the vector store")
    ask_p.add_argument("text")
    ask_p.add_argument("--top-k", type=int, default=5)
    ask_p.add_argument("--rerank", action=argparse.BooleanOptionalAction, default=None,
                       help="cross-encoder rerank; defaults to RERANK_ENABLED in .env")

    sub.add_parser("stats", help="print corpus, graph, and vector counts")
    sub.add_parser("verify", help="run the canned end-to-end checks")

    args = parser.parse_args(argv)

    if args.command == "scrape":
        _print(scrape.scrape(limit=args.limit, delay=args.delay))
    elif args.command == "parse":
        _print(parse.parse_all(limit=args.limit))
    elif args.command == "load":
        _print(graph.load(limit=args.limit, mode=args.relations, reset=args.reset))
    elif args.command == "embed":
        _print(
            vector.embed(
                limit=args.limit,
                recreate=args.recreate,
                chunk_target=args.chunk_target,
                chunk_overlap=args.chunk_overlap,
            )
        )
    elif args.command == "enrich":
        _print(llm.enrich(limit=args.limit, force=args.force))
    elif args.command == "ask":
        _print(ask(args.text, top_k=args.top_k, rerank=args.rerank))
    elif args.command == "stats":
        _print(stats.stats())
    elif args.command == "verify":
        _print(verify())


if __name__ == "__main__":
    main()
