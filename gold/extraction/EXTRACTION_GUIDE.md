# Extraction gold guide (E6)

Goal: measure precision/recall of the LLM extraction (`enrich` -> `data/llm/*.json`) against
human-annotated truth on the same pages.

## Fill `gold/extraction/gold.csv`

One row per fact. Two kinds:

| kind | columns to fill | example |
|---|---|---|
| `entity` | `entry_id`, `kind=entity`, `subject` | entity that matters but has no relation |
| `relation` | `entry_id`, `kind=relation`, `subject`, `relation`, `object` | one triple |

Rules:

- `entry_id` is the slug of the page (`abulurd-harkonnen`).
- `relation` MUST be one of the 19 schema labels (see PROJECT_OVERVIEW "Skema Relasi"); the
  checker rejects anything else.
- `subject`/`object` are the names as written on the page; do not resolve them yourself.
- `evidence` is optional but recommended: copy the sentence that supports the triple.
- Duplicate triples on the same page are flagged by `gold check-extraction`.
- Annotate only what the page actually says. When unsure, leave it out.

## Workflow

```sh
uv run hybridrag gold extract-sheets            # blank sheet, all entries (--limit for a subset)
# fill gold/extraction/gold.csv
uv run hybridrag gold check-extraction          # must report ok: true
uv run hybridrag gold score-extraction          # -> results/extraction.summary.json
```

`score-extraction` compares, per annotated page, the gold triples/entities against the triples
`enrich` produced, and reports precision/recall/F1 overall, per relation type, and per model
(the model name comes from each `data/llm/<entry_id>.json` cache file).
