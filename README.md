# hybrid-rag

Graph + vector pipeline over the [Lore Fortress](https://www.lorefortress.com/dune) Dune entries.

## What it builds

| Store | Contents |
|---|---|
| `data/raw/` | Cached entry HTML + `manifest.json` (gitignored) |
| `data/parsed/entries.jsonl` | JSON-LD fact card, prose sections, FAQ, sources, links (gitignored) |
| `data/llm/` | Per-entry LLM relation cache (gitignored) |
| `data/embed_state.json` | Active Qdrant collection signature (gitignored) |
| Neo4j | `Entry`, `Fact`, `Category`, `Author`, `Source`, `Entity` nodes and typed edges |
| Qdrant | One collection per embed signature: `<QDRANT_COLLECTION>-<hash of model, chunking, corpus subset>` - cached subsets coexist; `embed-list`/`embed-use` switch between them |

## Prerequisites

- Python 3.12 and `uv`
- A container host with the services in `compose.yaml` (Neo4j, Qdrant, optional Ollama); works with rootless Podman (`podman compose`)

```sh
cp .env.example .env      # set NEO4J_PASSWORD (8+ chars)
podman compose up -d      # or: docker compose up -d
uv sync
```

## Pipeline

```sh
hybridrag scrape                 # all /dune entry pages into data/raw
hybridrag parse                  # -> data/parsed/entries.jsonl
hybridrag load                   # card facts + prose links (structured mode)
hybridrag embed                  # chunks -> Qdrant
hybridrag enrich --limit 10      # optional prose relations via LLM
hybridrag load --relations both  # add LLM edges (--reset for a clean load)
hybridrag ask "Harkonnen Atreides feud"
hybridrag ask "Harkonnen Atreides feud" --rerank   # opt-in cross-encoder
hybridrag retrieve "Who rules Arrakis?" --method hybrid --k 10
hybridrag retrieve "Who rules Arrakis?" --method bm25   # sparse baseline
hybridrag stats
hybridrag verify
```

Every command accepts `--limit N` for a pilot. `scrape` resumes from cached files.

Progress bars and stage logs go to **stderr** (`processed/total`), so stdout stays clean JSON. Add `--quiet` to any command to silence them:

```sh
hybridrag embed                       # chunk/embed/upsert progress
hybridrag --quiet stats > stats.json  # JSON only
```

## UI

Two processes: the FastAPI backend and the Vite dev server, which proxies `/api` to port 8000.

```sh
# terminal 1
uv run --group ui uvicorn api.main:app --reload --port 8000

# terminal 2
cd web && npm install && npm run dev    # http://localhost:5173
```

The page is styled after duneawakening.com: gold-on-black palette (#f4cf8b accents, #e39de3 hovers), Archivo headings with Raleway body, diamond markers, black-50% cards with 8px corners, a hero-sized landing on the search view, and a footer with service status and legal line. It has a sticky top navigation with five sections. **Search** and **Ask** share a wide prompt box with example questions, and their output appears below it. **Search** shows the top chunks with score, section, full text, and a link back to the source entry. **Ask** runs the RAG generator over the retrieved context (or closed-book), can fill the question from the gold set, lists the context chunks the answer used, and shows a per-answer stats card (method, parameters, retrieved entries, citations, context size, timings). **Browse** browses the graph without a query; opening an entry shows a full article with prose sections, table of contents, fact card, FAQ, sources, relations, and a radial map. **Map** draws the relation graph, either global or focused on one entry, with pan, zoom, category filters, a relation filter that lists every Entry-to-Entry type present with its edge count, an entry limit up to the whole archive, and node click to article. **Evaluate** runs retrieval and answer evaluation against the gold query set, shows summary, per-hop, and per-query metrics, compares all four retrieval methods without generation, and downloads the current run as JSON or CSV. Qdrant, Neo4j, and the LLM endpoint must be reachable. The active tab, question, selected entry, and graph focus are kept in the URL.

`GET /api/health` checks Qdrant, Neo4j, and the LLM endpoint separately and reports the collection point count. `POST /api/search` takes `{"query", "top_k", "rerank"}` and returns the hits. `GET /api/entry/{entry_id}` returns the entry header, fact card, relations, and backlinks from Neo4j plus the article body, FAQ, and sources from `data/parsed/entries.jsonl`. `GET /api/entries` lists entries with `q` and `category` filters plus `limit`/`offset` paging and a total count, and `GET /api/categories` returns the categories with entry counts. `GET /api/graph` takes optional `seed`, `depth`, `limit`, and `category` and returns graph nodes and edges for the global map or an entry neighbourhood. `POST /api/ask` takes `{"query", "method", "mode", "top_k", "depth", "rerank"}` and returns the answer, cited entries, retrieved entries, context chunks, and timings. `GET /api/gold/queries` lists the gold questions without the gold answers. `POST /api/evaluate` takes `{"method", "limit", "hop", "depth", "rerank", "generate", "judge"}` and returns the summary plus per-query records; it writes a JSONL file under `results/`, while the full 94-query run stays on the CLI.

Related entries inside an article are clickable, so you can walk the graph from a search result. The article also draws the neighbourhood as a radial map; clickable nodes are entries, undecorated ones are plain entities. The **Map** tab uses the same graph at a larger scale.

Extraction modes:

- `structured` (default): fact card rows, prose `MENTIONS`, followed-from / mentioned-in.
- `llm`: structured plus prose relations, cached per page and validated against the relation enum and verbatim evidence.
- `both`: both sets of edges (LLM edges carry `source='llm'` metadata).

LLM mode uses any OpenAI-compatible endpoint. The compose file ships Ollama; pull the model first:

```sh
podman compose exec ollama ollama pull qwen3:1.7b
podman compose exec ollama ollama pull qwen3:8b   # RAGAS judge only
```

## Gold query set

Two LLM annotators label candidate questions independently; a third adjudicates disagreements.
Everything is CSV under `gold/` (committed).

For **human** annotation, generate prefilled sheets and follow `gold/ANNOTATION_GUIDE.md`:

```sh
uv run hybridrag gold sheets              # annotation_a.csv + annotation_b.csv
uv run hybridrag gold check               # blank/invalid cells and unknown slugs
```

After `gold merge`, a human adjudicator can fill the decision sheet instead of running the LLM
adjudicator (see `gold/ADJUDICATION_GUIDE.md`):

```sh
uv run hybridrag gold adjudicate-sheet    # decisions.csv for disagreement rows
uv run hybridrag gold check               # also validates decisions.csv
```

The sheets use the same columns as the CLI path, so either path feeds the same merge and finalize.

```sh
uv run hybridrag gold draft                       # candidates.csv from graph chains
uv run hybridrag gold annotate --annotator a      # annotation_a.csv (LLM path)
uv run hybridrag gold annotate --annotator b      # annotation_b.csv (independent)
uv run hybridrag gold merge                       # adjudication.csv
uv run hybridrag gold adjudicate                  # decisions.csv (disagreements only)
uv run hybridrag gold finalize                    # queries.csv + validation
uv run hybridrag gold kappa                       # inter-annotator agreement
```

Per-annotator and adjudicator models come from `.env` (`GOLD_ANNOTATOR_A_MODEL`,
`GOLD_ANNOTATOR_B_MODEL`, `GOLD_ADJUDICATOR_MODEL`).

## Answering and evaluation

```sh
hybridrag generate "Who rules Arrakis?" --method hybrid        # context-only answer
hybridrag generate "Who rules Arrakis?" --mode closed-book     # E9 baseline

hybridrag evaluate --method hybrid                             # Recall@K, MRR, precision@K
hybridrag evaluate --method hybrid --generate --judge          # + EM/F1 + LLM-judge
hybridrag evaluate --method hybrid --generate --judge --graph-triples  # + graph triples in context
hybridrag evaluate --method graph --hop 2                      # multihop slice

hybridrag bench traverse --depth 1 2 3 --repeats 5             # E3 Cypher latency
hybridrag bench stages --limit 10                              # E4 per-stage breakdown
hybridrag bench growth --subset 25 50 100 --yes                # E5 (destructive rebuild)
```

`evaluate` and `bench` write JSON to `results/` (`<method>.jsonl`, `<method>.summary.json`,
`bench_*.json`). `bench growth` replaces the loaded graph and Qdrant collection at every
subset, so only run it when nobody else is using the stores.

## Extraction quality (E6) and RAGAS (E7)

```sh
uv run hybridrag gold extract-sheets          # blank gold sheet, all entries
uv run hybridrag gold check-extraction        # validate after annotating
uv run hybridrag gold score-extraction        # P/R/F1 -> results/extraction.summary.json

uv run hybridrag evaluate --method hybrid --generate   # jsonl must contain context_texts
podman compose exec ollama ollama pull nomic-embed-text
uv run hybridrag ragas --input results/hybrid.jsonl    # -> results/ragas_summary.json
```

The extraction sheet format is described in `gold/extraction/EXTRACTION_GUIDE.md`. RAGAS
uses `RAGAS_JUDGE_MODEL` (must differ from the generator) and `RAGAS_EMBED_MODEL` through
Ollama.

## Configuration

Set these in `.env` (see `.env.example`); CLI flags override where available.

| Variable | Default | Purpose |
|---|---|---|
| `EMBED_MODEL` | `BAAI/bge-base-en-v1.5` | fastembed model; Qdrant dimension follows it |
| `CHUNK_TARGET` | `700` | chunk size in characters (`embed --chunk-target`) |
| `CHUNK_OVERLAP` | `0` | overlap in characters (`embed --chunk-overlap`) |
| `RERANK_ENABLED` | `false` | cross-encoder rerank (`ask --rerank/--no-rerank`) |
| `RERANK_MODEL` | `BAAI/bge-reranker-base` | reranker model |
| `LLM_MODEL` | `qwen3:1.7b` | shared fallback for the roles below |
| `GENERATE_MODEL` | `LLM_MODEL` | answer generation (`generate`, `evaluate --generate`) |
| `ENRICH_MODEL` | `LLM_MODEL` | relation extraction model for `enrich`; use a non-thinking model |
| `RAGAS_JUDGE_MODEL` | `qwen3:8b` | RAGAS judge, must differ from the generator |
| `RAGAS_EMBED_MODEL` | `nomic-embed-text` | Ollama embedding model for RAGAS answer relevancy |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | native Ollama API (embeddings) |
| `GOLD_ANNOTATOR_A_MODEL` | `qwen3:1.7b` | gold-set annotator A |
| `GOLD_ANNOTATOR_B_MODEL` | `qwen3:4b` | gold-set annotator B (independent) |
| `GOLD_ADJUDICATOR_MODEL` | `qwen3:8b` | resolves annotator disagreements |

Changing `EMBED_MODEL` or the chunking settings requires `embed --recreate`.

## Notes

- The corpus is kept local and is not republished. Keep the attribution fields (`url`, `author`, `sources`) with any derived data.
- Free-text card values stay queryable as `Fact` nodes even when they cannot be resolved to another entry. Only resolved values become semantic edges; there is no fuzzy matching in v1.
- Tests: `uv run pytest` (integration tests skip unless Neo4j/Qdrant are reachable).
