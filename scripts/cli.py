from __future__ import annotations

import argparse
import json

from . import bench, evaluate, generate, gold, graph, llm, parse, progress, ragas_eval, retrieval, scrape, significance, stats, vector
from .query import ask, verify


def _print(payload: dict | list) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="hybridrag", description="Dune lore graph + vector pipeline")
    parser.add_argument("-q", "--quiet", action="store_true", help="disable progress output")
    parser.set_defaults(quiet=False)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-q", "--quiet", action="store_true", default=argparse.SUPPRESS,
                        help="disable progress output")
    sub = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("scrape", "download entry pages into data/raw"),
        ("parse", "extract JSON-LD card, prose, and links into data/parsed"),
        ("embed", "chunk and embed entries into Qdrant"),
        ("enrich", "extract prose relations with the configured LLM"),
    ):
        p = sub.add_parser(name, help=help_text, parents=[common])
        p.add_argument("--limit", type=int, default=None)

    scrape_p = sub.choices["scrape"]
    scrape_p.add_argument("--delay", type=float, default=0.3)

    embed_p = sub.choices["embed"]
    embed_p.add_argument("--recreate", action="store_true", help="drop and rebuild the Qdrant collection")
    embed_p.add_argument("--chunk-target", type=int, default=None, help="chunk size in characters")
    embed_p.add_argument("--chunk-overlap", type=int, default=None, help="overlap between chunks in characters")

    enrich_p = sub.choices["enrich"]
    enrich_p.add_argument("--force", action="store_true", help="ignore the per-page cache")

    load_p = sub.add_parser("load", help="load the graph into Neo4j", parents=[common])
    load_p.add_argument("--limit", type=int, default=None)
    load_p.add_argument("--relations", choices=["structured", "llm", "both"], default="structured")
    load_p.add_argument("--reset", action="store_true", help="delete all nodes before loading")

    ask_p = sub.add_parser("ask", help="semantic search over the vector store", parents=[common])
    ask_p.add_argument("text")
    ask_p.add_argument("--top-k", type=int, default=5)
    ask_p.add_argument("--rerank", action=argparse.BooleanOptionalAction, default=None,
                       help="cross-encoder rerank; defaults to RERANK_ENABLED in .env")

    retrieve_p = sub.add_parser("retrieve", help="rank entries with a vector, graph, BM25, or hybrid retriever", parents=[common])
    retrieve_p.add_argument("text")
    retrieve_p.add_argument("--method", choices=retrieval.METHODS, default="hybrid")
    retrieve_p.add_argument("--k", type=int, default=10)
    retrieve_p.add_argument("--depth", type=int, default=2, help="graph traversal hops (1-3)")
    retrieve_p.add_argument("--rerank", action=argparse.BooleanOptionalAction, default=None)

    generate_p = sub.add_parser("generate", help="answer from retrieved context, or closed-book",
                                parents=[common])
    generate_p.add_argument("text")
    generate_p.add_argument("--method", choices=retrieval.METHODS, default="hybrid")
    generate_p.add_argument("--mode", choices=generate.MODES, default="rag")
    generate_p.add_argument("--k", type=int, default=10)
    generate_p.add_argument("--depth", type=int, default=2)
    generate_p.add_argument("--rerank", action=argparse.BooleanOptionalAction, default=None)
    generate_p.add_argument("--graph-triples", action="store_true",
                            help="add graph triples of the retrieved entries to the context")

    evaluate_p = sub.add_parser("evaluate", help="score retrieval and answers against gold/queries.csv",
                                parents=[common])
    evaluate_p.add_argument("--method", choices=retrieval.METHODS, default="hybrid")
    evaluate_p.add_argument("--limit", type=int, default=None)
    evaluate_p.add_argument("--hop", type=int, choices=[1, 2, 3], default=None)
    evaluate_p.add_argument("--generate", action="store_true", help="also generate answers (EM/F1)")
    evaluate_p.add_argument("--judge", action="store_true", help="LLM-judge answers")
    evaluate_p.add_argument("--mode", choices=generate.MODES, default="rag",
                            help="closed-book answers without retrieval (E9); implies --generate")
    evaluate_p.add_argument("--depth", type=int, default=2)
    evaluate_p.add_argument("--rerank", action=argparse.BooleanOptionalAction, default=None)
    evaluate_p.add_argument("--graph-triples", action="store_true",
                            help="generate with graph triples added to the context")
    evaluate_p.add_argument("--output", default=None, help="results file name (default <method>.jsonl)")

    bench_p = sub.add_parser("bench", help="latency and growth benchmarks (E3-E5)", parents=[common])
    bench_sub = bench_p.add_subparsers(dest="bench_command", required=True)

    traverse_p = bench_sub.add_parser("traverse", help="Cypher latency per traversal depth",
                                      parents=[common])
    traverse_p.add_argument("text", nargs="?", default=None,
                            help="single query override (default: the 10-query standard set)")
    traverse_p.add_argument("--depth", type=int, nargs="+", default=[1, 2, 3])
    traverse_p.add_argument("--repeats", type=int, default=5)
    traverse_p.add_argument("--k", type=int, default=10)

    stages_p = bench_sub.add_parser("stages", help="per-stage latency for each retriever",
                                    parents=[common])
    stages_p.add_argument("--method", dest="methods", nargs="+", choices=retrieval.METHODS,
                          default=list(retrieval.METHODS))
    stages_p.add_argument("--limit", type=int, default=10)
    stages_p.add_argument("--depth", type=int, default=2)
    stages_p.add_argument("--rerank", action=argparse.BooleanOptionalAction, default=None)

    growth_p = bench_sub.add_parser("growth", help="rebuild graph/vectors per subset (destructive)",
                                    parents=[common])
    growth_p.add_argument("--subset", type=int, nargs="+", default=[25, 50, 100])
    growth_p.add_argument("--relations", choices=["structured", "llm", "both"], default="structured")
    growth_p.add_argument("--latency-queries", type=int, default=40,
                          help="gold questions used for the latency slice (default 40)")
    growth_p.add_argument("--yes", action="store_true", help="confirm the rebuild")

    sub.add_parser("embed-list", help="list cached Qdrant collections and the active one", parents=[common])
    use_p = sub.add_parser("embed-use", help="activate a cached collection by name or signature", parents=[common])
    use_p.add_argument("collection")

    sub.add_parser("stats", help="print corpus, graph, and vector counts", parents=[common])
    sub.add_parser("verify", help="run the canned end-to-end checks", parents=[common])
    sub.add_parser("compare", help="side-by-side table of results/*.summary.json", parents=[common])

    sig_p = sub.add_parser("significance", help="bootstrap CI and paired Wilcoxon over results/*.jsonl",
                           parents=[common])
    sig_p.add_argument("--results", default=None, help="results directory")
    sig_p.add_argument("--methods", nargs="+", default=list(significance.DEFAULT_METHODS))
    sig_p.add_argument("--metrics", nargs="+", default=list(significance.DEFAULT_METRICS))
    sig_p.add_argument("--bootstrap", type=int, default=10_000)
    sig_p.add_argument("--seed", type=int, default=42)
    sig_p.add_argument("--output", default=None, help="results file name (default significance.json)")

    ragas_p = sub.add_parser("ragas", help="RAGAS scores over an evaluate results jsonl (E7)",
                             parents=[common])
    ragas_p.add_argument("--input", default="results/hybrid.jsonl")
    ragas_p.add_argument("--limit", type=int, default=None)
    ragas_p.add_argument("--output", default=None,
                         help="results file name (default ragas_<input-stem>_summary.json)")

    gold_p = sub.add_parser("gold", help="build the gold query set with LLM annotators", parents=[common])
    gold_sub = gold_p.add_subparsers(dest="gold_command", required=True)

    draft_p = gold_sub.add_parser("draft", help="generate candidate questions from graph chains", parents=[common])
    draft_p.add_argument("--limit", type=int, default=None)
    draft_p.add_argument("--plan", type=str, default="36,36,24,13",
                         help="candidate allocation per bucket: 1-hop,2-hop,3-hop,list/aggregation")
    draft_p.add_argument("--polish", action=argparse.BooleanOptionalAction, default=True,
                         help="rewrite drafts with the LLM (default on)")

    annotate_p = gold_sub.add_parser("annotate", help="annotate candidates with one LLM", parents=[common])
    annotate_p.add_argument("--annotator", choices=["a", "b"], required=True)
    annotate_p.add_argument("--limit", type=int, default=None)

    sheets_p = gold_sub.add_parser("sheets", help="write prefilled annotation CSVs for human annotators",
                                   parents=[common])
    sheets_p.add_argument("--force", action="store_true", help="overwrite sheets that already contain annotations")

    extraction_p = gold_sub.add_parser("extract-sheets", help="write a blank gold-extraction sheet (E6)",
                                       parents=[common])
    extraction_p.add_argument("--limit", type=int, default=None, help="only the first N entries (default: all)")
    extraction_p.add_argument("--force", action="store_true", help="overwrite the existing sheet")

    gold_sub.add_parser("check-extraction", help="validate gold/extraction/gold.csv before scoring",
                        parents=[common])
    gold_sub.add_parser("score-extraction", help="precision/recall of extraction vs the gold sheet (E6)",
                        parents=[common])

    gold_sub.add_parser("check", help="validate the annotation sheets before merging", parents=[common])

    gold_sub.add_parser("merge", help="merge both annotations into the adjudication CSV", parents=[common])

    adjudicate_p = gold_sub.add_parser("adjudicate", help="resolve disagreements with the judge LLM", parents=[common])
    adjudicate_p.add_argument("--all", action="store_true", help="adjudicate every row, not only disagreements")
    adjudicate_p.add_argument("--limit", type=int, default=None)
    adjudicate_p.add_argument("--force", action="store_true", help="overwrite decisions.csv that already has decisions")

    adjudicate_sheet_p = gold_sub.add_parser(
        "adjudicate-sheet", help="write a prefilled decisions.csv for a human adjudicator", parents=[common])
    adjudicate_sheet_p.add_argument("--all", action="store_true", help="include agreed rows, not only disagreements")
    adjudicate_sheet_p.add_argument("--force", action="store_true",
                                    help="overwrite decisions.csv that already has decisions")

    gold_sub.add_parser("finalize", help="write gold/queries.csv from agreed + adjudicated rows", parents=[common])
    gold_sub.add_parser("kappa", help="report inter-annotator agreement", parents=[common])

    args = parser.parse_args(argv)
    progress.configure(not args.quiet)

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
    elif args.command == "retrieve":
        _print(retrieval.retrieve(args.text, method=args.method, top_k=args.k,
                                  depth=args.depth, rerank=args.rerank))
    elif args.command == "generate":
        _print(generate.answer(args.text, method=args.method, mode=args.mode, top_k=args.k,
                               depth=args.depth, rerank=args.rerank,
                               with_triples=args.graph_triples))
    elif args.command == "evaluate":
        _print(evaluate.evaluate(
            method=args.method,
            limit=args.limit,
            hop=args.hop,
            depth=args.depth,
            rerank=args.rerank,
            generate_answers=args.generate,
            judge=args.judge,
            output=args.output,
            with_triples=args.graph_triples,
            mode=args.mode,
        ))
    elif args.command == "bench":
        _print(_run_bench(args))
    elif args.command == "embed-list":
        _print(vector.list_collections())
    elif args.command == "embed-use":
        _print(vector.use_collection(args.collection))
    elif args.command == "stats":
        _print(stats.stats())
    elif args.command == "compare":
        _print(evaluate.compare_results())
    elif args.command == "significance":
        _print(significance.run(
            results_dir=args.results,
            methods=tuple(args.methods),
            metrics=tuple(args.metrics),
            iterations=args.bootstrap,
            seed=args.seed,
            output=args.output,
            quiet=args.quiet,
        ))
    elif args.command == "ragas":
        _print(ragas_eval.run_ragas(args.input, limit=args.limit, output=args.output))
    elif args.command == "verify":
        _print(verify())
    elif args.command == "gold":
        _print(_run_gold(args))


def _run_gold(args) -> dict:
    if args.gold_command == "draft":
        return gold.draft(limit=args.limit, polish=args.polish, plan=gold.parse_plan(args.plan))
    if args.gold_command == "annotate":
        return gold.annotate(args.annotator, limit=args.limit)
    if args.gold_command == "sheets":
        return gold.sheets(force=args.force)
    if args.gold_command == "extract-sheets":
        return gold.extract_sheets(limit=args.limit, force=args.force)
    if args.gold_command == "check-extraction":
        return gold.check_extraction()
    if args.gold_command == "score-extraction":
        return gold.score_extraction()
    if args.gold_command == "check":
        return gold.check_sheets()
    if args.gold_command == "merge":
        return gold.merge()
    if args.gold_command == "adjudicate":
        return gold.adjudicate(only_disagreements=not args.all, limit=args.limit, force=args.force)
    if args.gold_command == "adjudicate-sheet":
        return gold.adjudicate_sheet(all_rows=args.all, force=args.force)
    if args.gold_command == "finalize":
        return gold.finalize()
    if args.gold_command == "kappa":
        return gold.report_kappa()
    raise SystemExit(f"unknown gold step: {args.gold_command}")


def _run_bench(args) -> dict:
    if args.bench_command == "traverse":
        report = bench.traverse(args.text, tuple(args.depth), args.repeats, args.k)
        return {**report, "output": bench.save(report, "bench_traverse.json")}
    if args.bench_command == "stages":
        report = bench.stages(tuple(args.methods), args.limit, args.depth, args.rerank)
        return {**report, "output": bench.save(report, "bench_stages.json")}
    if args.bench_command == "growth":
        if not args.yes:
            raise SystemExit("bench growth rebuilds Neo4j and Qdrant; re-run with --yes")
        report = bench.growth(tuple(args.subset), args.relations, args.latency_queries)
        return {**report, "output": bench.save(report, "bench_growth.json")}
    raise SystemExit(f"unknown bench step: {args.bench_command}")


if __name__ == "__main__":
    main()
