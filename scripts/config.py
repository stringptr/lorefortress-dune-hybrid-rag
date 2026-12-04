from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "raw"
PARSED = DATA / "parsed"
LLM_CACHE = DATA / "llm"
GOLD = ROOT / "gold"
RESULTS = ROOT / "results"

SITE = "https://www.lorefortress.com"
USER_AGENT = "lostmediawiki-research/0.1 (local course project)"

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "neo4j")

QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "dune_chunks")

EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")

CHUNK_TARGET = int(os.getenv("CHUNK_TARGET", "700"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "0"))

# Weighted-fusion ablation (E8): scale the graph ranking's RRF contribution.
# 1.0 = plain RRF; 0.5 = semantic-leaning; 2.0 = graph-leaning.
HYBRID_GRAPH_WEIGHT = float(os.getenv("HYBRID_GRAPH_WEIGHT", "1.0"))

RERANK_ENABLED = os.getenv("RERANK_ENABLED", "false").lower() in {"1", "true", "yes", "on"}
RERANK_MODEL = os.getenv("RERANK_MODEL", "BAAI/bge-reranker-base")

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "ollama")
# Native Ollama API (no /v1) for things like RAGAS embeddings
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:7b-instruct")
# Answer generation model (defaults to LLM_MODEL), separate from extraction
GENERATE_MODEL = os.getenv("GENERATE_MODEL") or LLM_MODEL
# Extraction can use a cheaper non-thinking model than the generator
ENRICH_MODEL = os.getenv("ENRICH_MODEL") or LLM_MODEL
RAGAS_JUDGE_MODEL = os.getenv("RAGAS_JUDGE_MODEL", "qwen3:8b")
# Answer relevancy embeds question/answer pairs; any ollama embedding model works
RAGAS_EMBED_MODEL = os.getenv("RAGAS_EMBED_MODEL", "nomic-embed-text")

# Gold-set annotation roles (any Ollama/OpenAI-compatible model)
GOLD_ANNOTATOR_A_MODEL = os.getenv("GOLD_ANNOTATOR_A_MODEL", "qwen3:1.7b")
GOLD_ANNOTATOR_B_MODEL = os.getenv("GOLD_ANNOTATOR_B_MODEL", "qwen3:4b")
GOLD_ADJUDICATOR_MODEL = os.getenv("GOLD_ADJUDICATOR_MODEL", "qwen3:8b")
GOLD_CACHE = DATA / "gold"
