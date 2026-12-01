# lostmediawiki-hybrid-rag

Graph + vector pipeline over the [Lore Fortress](https://www.lorefortress.com/dune) Dune entries.

## What it builds

| Store | Contents |
|---|---|
| `data/raw/` | Cached entry HTML + `manifest.json` (gitignored) |
| `data/parsed/entries.jsonl` | JSON-LD fact card, prose sections, FAQ, sources, links (gitignored) |
| `data/llm/` | Per-entry LLM relation cache (gitignored) |
| Neo4j | `Entry`, `Fact`, `Category`, `Author`, `Source`, `Entity` nodes and typed edges |
| Qdrant | Chunk embeddings for semantic search (fastembed model set by `EMBED_MODEL`) |

## Prerequisites

- Python 3.12 and `uv`
- A Docker host with the services in `compose.yaml` (Neo4j, Qdrant, optional Ollama)

```sh
cp .env.example .env      # set NEO4J_PASSWORD (8+ chars)
docker compose up -d
uv sync
```

## Pipeline

```sh
uv run lostmediawiki scrape                 # all /dune entry pages into data/raw
uv run lostmediawiki parse                  # -> data/parsed/entries.jsonl
uv run lostmediawiki load                   # card facts + prose links (structured mode)
uv run lostmediawiki embed                  # chunks -> Qdrant
uv run lostmediawiki enrich --limit 10      # optional prose relations via LLM
uv run lostmediawiki load --relations both  # add LLM edges (--reset for a clean load)
uv run lostmediawiki ask "Harkonnen Atreides feud"
uv run lostmediawiki stats
uv run lostmediawiki verify
```

Every command accepts `--limit N` for a pilot. `scrape` resumes from cached files.

Extraction modes:

- `structured` (default): fact card rows, prose `MENTIONS`, followed-from / mentioned-in.
- `llm`: structured plus prose relations, cached per page and validated against the relation enum and verbatim evidence.
- `both`: both sets of edges (LLM edges carry `source='llm'` metadata).

LLM mode uses any OpenAI-compatible endpoint. The compose file ships Ollama; pull the model first:

```sh
docker compose exec ollama ollama pull qwen2.5:7b-instruct
```

## Notes

- The corpus is kept local and is not republished. Keep the attribution fields (`url`, `author`, `sources`) with any derived data.
- Free-text card values stay queryable as `Fact` nodes even when they cannot be resolved to another entry. Only resolved values become semantic edges; there is no fuzzy matching in v1.
- Tests: `uv run pytest` (integration tests skip unless Neo4j/Qdrant are reachable).
