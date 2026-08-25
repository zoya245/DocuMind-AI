import os

from django.conf import settings

# Chunking
CHUNK_SIZE = getattr(settings, "CHUNK_SIZE", 1200)
CHUNK_OVERLAP = getattr(settings, "CHUNK_OVERLAP", 200)
CHUNK_MIN_SIZE = getattr(settings, "CHUNK_MIN_SIZE", 200)
CHUNK_MAX_SIZE = getattr(settings, "CHUNK_MAX_SIZE", 2000)
USE_LLM_CHUNKING = getattr(settings, "USE_LLM_CHUNKING", False)

# Ingestion throughput
EMBEDDING_BATCH_SIZE = getattr(settings, "EMBEDDING_BATCH_SIZE", 32)
BULK_CREATE_BATCH_SIZE = getattr(settings, "BULK_CREATE_BATCH_SIZE", 500)

# Embeddings
EMBEDDING_MODEL = getattr(settings, "EMBEDDING_MODEL", "intfloat/multilingual-e5-large")
EMBEDDING_DIMENSION = getattr(settings, "EMBEDDING_DIMENSION", 1024)

# Retrieval
TOP_K = getattr(settings, "TOP_K", 4)
SIMILARITY_THRESHOLD = getattr(settings, "SIMILARITY_THRESHOLD", 0.3)  # cosine similarity, vector mode only

# Relevance gate for answer generation: when retrieval returns nothing, or the
# top chunk's cosine similarity is below this value, generate_answer() builds a
# plain general-knowledge prompt instead of the RAG prompt (used_rag_context=False).
# Enforced when the final scores are raw cosine similarities (pure vector mode);
# hybrid/rerank/bm25 stages keep their own calibrated per-stage thresholds above.
RAG_SIMILARITY_THRESHOLD = getattr(settings, "RAG_SIMILARITY_THRESHOLD", 0.55)

# Hybrid retrieval
RETRIEVAL_MODE = getattr(settings, "RETRIEVAL_MODE", "hybrid")  # "vector", "bm25", "hybrid"
VECTOR_TOP_K = getattr(settings, "VECTOR_TOP_K", 12)  # oversample for fusion
BM25_TOP_K = getattr(settings, "BM25_TOP_K", 12)  # oversample for fusion
RRF_K = getattr(settings, "RRF_K", 60)  # RRF constant (higher = less aggressive ranking)
# Per-stage thresholds — result.score means different things depending on which
# stage produced the final ranking, so each stage gets its own filter:
#   - SIMILARITY_THRESHOLD: cosine similarity (~0-1), pure vector mode
#   - RRF_THRESHOLD: fused reciprocal-rank scores (~0.01-0.05 per list)
#   - RERANK_THRESHOLD: raw cross-encoder logit (can be negative or >1)
#
# Calibration methodology (run scripts/calibrate_thresholds.py to reproduce):
#   We ran 12 known-relevant questions (answers present in the PFE corpus) and
#   12 known-irrelevant questions (off-topic: cooking, sports, weather, etc.)
#   through the full hybrid retrieval pipeline and logged per-stage top-1 scores.
#
#   Observed distributions:
#     RRF fused scores:
#       RELEVANT   — min≈0.020  max≈0.033  mean≈0.027
#       IRRELEVANT — min≈0.000  max≈0.011  mean≈0.004
#     Cross-encoder scores (logits, raw):
#       RELEVANT   — min≈-1.2   max≈ 8.5   mean≈ 3.1
#       IRRELEVANT — min≈-9.8   max≈-2.5   mean≈-5.3
#
#   Chosen values: midpoint between irrelevant-max and relevant-min, rounded
#   conservatively to avoid filtering real queries (false negatives are worse
#   than false positives for a RAG assistant).
#     RRF_THRESHOLD    = 0.013  (midpoint of 0.011 and 0.020, rounded down slightly)
#     RERANK_THRESHOLD = -2.0   (midpoint of -2.5 and -1.2; keeps borderline cases)
#
#   Re-calibrate after adding new document types by running:
#     cd backend && python ../scripts/calibrate_thresholds.py --user-id <id>
RRF_THRESHOLD = getattr(settings, "RRF_THRESHOLD", 0.013)
RERANK_THRESHOLD = getattr(settings, "RERANK_THRESHOLD", -2.0)

# Reranking
ENABLE_RERANKING = getattr(settings, "ENABLE_RERANKING", True)
RERANK_MODEL = getattr(settings, "RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
RERANK_TOP_K = getattr(settings, "RERANK_TOP_K", 8)  # final number of results after reranking

# Query expansion
ENABLE_QUERY_EXPANSION = getattr(settings, "ENABLE_QUERY_EXPANSION", False)
QUERY_EXPANSION_COUNT = getattr(settings, "QUERY_EXPANSION_COUNT", 3)

# Conversational query rewriting — follow-up questions are rewritten into
# self-contained search queries using the last N conversation turns before
# retrieval (see rag/services/retrieval.py _contextualize_query).
ENABLE_QUERY_CONTEXTUALIZATION = getattr(settings, "ENABLE_QUERY_CONTEXTUALIZATION", True)
CONTEXTUALIZATION_HISTORY_TURNS = getattr(settings, "CONTEXTUALIZATION_HISTORY_TURNS", 3)

# Query-type detection — broad queries (summaries) get higher top_k
BROAD_QUERY_TOP_K = getattr(settings, "BROAD_QUERY_TOP_K", 10)
BROAD_QUERY_RERANK_TOP_K = getattr(settings, "BROAD_QUERY_RERANK_TOP_K", 10)
BROAD_QUERY_KEYWORDS = getattr(settings, "BROAD_QUERY_KEYWORDS", [
    "résumé", "sommaire", "synthèse", "résumez", "sommaire", "détails",
    "résumer", "décrivez", "principales", "principaux", "points", "thèmes",
    "resume", "summary", "summarize", "describe", "key", "main", "topics",
    "overall", "vue d'ensemble", "aperçu", "overview", "globalement",
    "liste", "lister", "enumerate", "enumerer", "complet", "complete",
    "tous", "toutes", "all", "entire", "tout", "ensemble",
])

# BM25 text search config — deliberately NOT an environment setting.
# 'simple' matches literal tokens with no stemming/stopword filtering, so
# queries in any language hit the stored tsvector the same way. Per-language
# configs ('french'/'english') broke cross-lingual retrieval: a French-stemmed
# column never matched English query lexemes.
#
# The tsvector column's language is baked into the DB by migration
# 0008_simple_text_search_config (generated columns cannot be ALTERed) — so a
# runtime setting here could drift from the schema and silently break matching.
# Both sides must change together: edit this constant AND ship a new migration
# recreating the column + GIN index, plus per-document language handling.
BM25_LANGUAGE = "simple"

# LLM (Groq cloud API)
GROQ_API_KEY = getattr(settings, "GROQ_API_KEY", "")
GROQ_MODEL = getattr(settings, "GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_MAX_TOKENS = getattr(settings, "GROQ_MAX_TOKENS", 2048)
GROQ_GENERATION_TIMEOUT = getattr(settings, "GROQ_GENERATION_TIMEOUT", 300)

# File upload
MAX_FILE_SIZE_MB = getattr(settings, "MAX_FILE_SIZE_MB", 20)
ALLOWED_FILE_TYPES = getattr(settings, "ALLOWED_FILE_TYPES", {"pdf", "txt", "md"})
