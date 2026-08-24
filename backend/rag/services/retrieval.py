"""Hybrid retrieval pipeline for the RAG system.

Strategy:
  0. (Optional) Conversational rewriting — resolve follow-up questions
     against recent turns before any retrieval work
  1. (Optional) Query expansion — paraphrase the query for robust embeddings
  2. Query-type detection — classify broad vs narrow for dynamic top_k
  3. Vector search — cosine similarity via pgvector HNSW index
  4. BM25 full-text search — PostgreSQL tsvector + GIN index
  5. Reciprocal Rank Fusion (RRF) — combine the two ranked lists
  6. (Optional) Cross-encoder reranking — re-score the fused top-K
  7. Threshold filter — per-stage thresholds (SIMILARITY_THRESHOLD for
     cosine scores, RRF_THRESHOLD for fused scores, RERANK_THRESHOLD for
     cross-encoder logits; bm25-only mode relies on rank cutoff alone)

All steps are modular and controlled by config flags.

Cross-lingual conventions:
  - E5 embedding models require task prefixes: queries are embedded as
    "query: <text>" here; passages get "passage: <text>" at ingestion time
    (rag/services/ingestion.py). Skipping a prefix degrades retrieval,
    especially across languages.
  - BM25 uses PostgreSQL's 'simple' text search config on both the stored
    tsvector column (see migration 0008) and websearch_to_tsquery(), so
    tokens match literally regardless of query language ('french' stemming
    broke English queries). BM25_LANGUAGE defaults to 'simple'; per-language
    configs can be reintroduced later via rag.services.config.
"""

import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
from pgvector.django import CosineDistance

from rag.models import Chunk
from rag.services.config import (
    BM25_LANGUAGE,
    BM25_TOP_K,
    BROAD_QUERY_KEYWORDS,
    BROAD_QUERY_RERANK_TOP_K,
    BROAD_QUERY_TOP_K,
    CONTEXTUALIZATION_HISTORY_TURNS,
    ENABLE_QUERY_CONTEXTUALIZATION,
    ENABLE_QUERY_EXPANSION,
    ENABLE_RERANKING,
    QUERY_EXPANSION_COUNT,
    RERANK_MODEL,
    RERANK_THRESHOLD,
    RERANK_TOP_K,
    RETRIEVAL_MODE,
    RRF_K,
    RRF_THRESHOLD,
    SIMILARITY_THRESHOLD,
    TOP_K,
    VECTOR_TOP_K,
)

logger = logging.getLogger(__name__)


@dataclass
class RetrievalResult:
    chunk: Chunk
    score: float


# ---------------------------------------------------------------------------
# Model singletons
# ---------------------------------------------------------------------------

_embedding_model = None
_reranker = None
# Locks ensure that under Celery's thread-pool workers, only one thread
# initialises each model; all others wait rather than loading a second copy.
_embedding_model_lock = threading.Lock()
_reranker_lock = threading.Lock()


def _get_embedding_model():
    global _embedding_model
    # Fast path — model already loaded, no lock needed
    if _embedding_model is not None:
        return _embedding_model
    with _embedding_model_lock:
        # Re-check inside the lock in case another thread just finished loading
        if _embedding_model is None:
            from sentence_transformers import SentenceTransformer
            import torch

            from rag.services.config import EMBEDDING_MODEL

            device = "cuda" if torch.cuda.is_available() else "cpu"
            _embedding_model = SentenceTransformer(EMBEDDING_MODEL, device=device)
            logger.info(f"Loaded embedding model: {EMBEDDING_MODEL} on {device} (id={id(_embedding_model)})")
    return _embedding_model


def _get_reranker():
    global _reranker
    if _reranker is not None:
        return _reranker
    with _reranker_lock:
        if _reranker is None:
            from sentence_transformers import CrossEncoder
            import torch

            device = "cuda" if torch.cuda.is_available() else "cpu"
            _reranker = CrossEncoder(RERANK_MODEL, device=device)
            logger.info(f"Loaded reranker model: {RERANK_MODEL} on {device}")
    return _reranker


# ---------------------------------------------------------------------------
# Conversational query rewriting
# ---------------------------------------------------------------------------

@lru_cache(maxsize=128)
def _contextualize_query_cached(
    question: str, history: tuple
) -> str:
    """LRU-cached Groq rewrite — turns are (role, content) tuples.

    The cache is keyed on (question, full history), and history grows with
    every turn, so long conversations effectively never hit. It still pays
    off for the common cases: retries of the same request, SSE reconnects,
    and duplicate dispatches within one turn.
    """
    from rag.services.llm import query_llm

    # Oldest first in the prompt so the exchange reads naturally; the
    # caller supplies turns most-recent-first (cheap slice from the DB).
    turns = "\n".join(
        f"{'User' if role == 'user' else 'Assistant'}: {content}"
        for role, content in reversed(history)
    )
    prompt = (
        "Rewrite the follow-up question below as ONE self-contained search "
        "query that can be understood without seeing the conversation.\n"
        "Rules:\n"
        "- Resolve pronouns, implicit references and ellipsis using the "
        "conversation history (e.g. 'il' -> the entity it refers to).\n"
        "- Do NOT answer the question. Only rewrite it.\n"
        "- Keep the language of the question exactly as-is; never translate.\n"
        "- Keep it concise; drop politeness filler.\n"
        "- Return ONLY the rewritten query on a single line — no quotes, "
        "no explanation, no markdown.\n\n"
        f"Conversation history:\n{turns}\n\n"
        f"Follow-up question: {question}\n\n"
        "Rewritten standalone query:"
    )

    try:
        text = query_llm(prompt, timeout=30)
        rewritten = ""
        for line in text.splitlines():
            line = line.strip().strip("\"'`* ").rstrip(".!?")
            if line:
                rewritten = line
                break
        if not rewritten:
            logger.warning("Query contextualization returned empty response")
            return question
        return rewritten
    except Exception as e:
        logger.warning(f"Query contextualization failed, using original: {e}")
        return question


def _contextualize_query(question: str, history: list | None) -> str:
    """Rewrite a follow-up question into a standalone search query.

    ``history`` is a list of {"role": "user"|"assistant", "content": str}
    dicts, most recent first (as sliced straight from Message queries).
    Returns the original question unchanged when there is no history to
    resolve, when contextualization is disabled, or on any LLM failure —
    this path must never raise or block retrieval.
    """
    if not ENABLE_QUERY_CONTEXTUALIZATION or not history:
        return question

    turns = tuple(
        (str(m.get("role", "")), str(m.get("content", "")))
        for m in history
        if m.get("content")
    )
    if not turns:
        return question

    rewritten = _contextualize_query_cached(question, turns)
    if rewritten != question:
        logger.info(f"Query contextualized: {question!r} -> {rewritten!r}")
    else:
        logger.debug(f"Query contextualization left question unchanged: {question!r}")
    return rewritten


# ---------------------------------------------------------------------------
# Query-type detection
# ---------------------------------------------------------------------------

def _is_broad_query(question: str) -> bool:
    """Detect whether a query is broad/summary vs narrow/factual.

    Broad queries ask for overviews, summaries, lists, or comprehensive
    descriptions and need more chunks. Narrow queries ask for specific
    facts and need fewer, more targeted chunks.
    """
    q = question.lower()
    return any(kw in q for kw in BROAD_QUERY_KEYWORDS)


# ---------------------------------------------------------------------------
# Query expansion
# ---------------------------------------------------------------------------

@lru_cache(maxsize=128)
def _expand_query_cached(question: str) -> tuple:
    """LRU-cached Groq call — repeated identical questions skip the LLM."""
    import json

    from rag.services.llm import query_llm

    prompt = (
        f"Generate {QUERY_EXPANSION_COUNT} alternative phrasings of the following question. "
        f"Return ONLY a JSON array of strings, no other text.\n\n"
        f"Question: {question}"
    )

    try:
        text = query_llm(prompt, timeout=30)
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if match:
            paraphrases = json.loads(match.group())
            result = tuple(
                [question] + [p for p in paraphrases if isinstance(p, str) and p.strip()]
            )
            logger.info(f"Query expanded: {len(result)} variants")
            return result
    except Exception as e:
        logger.warning(f"Query expansion failed, using original: {e}")

    return (question,)


def _expand_query(question: str) -> list[str]:
    """Generate paraphrases of the query for embedding averaging.

    Cached in-memory by question string so identical repeat questions
    don't re-hit Groq.
    """
    cached = _expand_query_cached(question)
    info = _expand_query_cached.cache_info()
    if info.hits > 0:
        logger.info(f"Query expansion cache hit ({info})")
    return list(cached)


# ---------------------------------------------------------------------------
# Vector search
# ---------------------------------------------------------------------------

def _vector_search(
    query_embedding: list, user_id: int, top_k: int
) -> list[RetrievalResult]:
    """Pure cosine-similarity search via pgvector."""
    qs = Chunk.objects.filter(
        document__owner_id=user_id,
        document__status="ready",
        embedding__isnull=False,
    ).annotate(
        distance=CosineDistance("embedding", query_embedding)
    ).order_by("distance")[:top_k]

    results = []
    for chunk in qs:
        score = 1 - chunk.distance
        results.append(RetrievalResult(chunk=chunk, score=score))

    logger.info(f"Vector search returned {len(results)} results")
    return results


# ---------------------------------------------------------------------------
# BM25 full-text search
# ---------------------------------------------------------------------------

def _detect_language(query_text: str) -> str | None:
    """Best-effort query language detection (ISO 639-1 code or None).

    langdetect is probabilistic; short queries (single tokens, part numbers)
    can raise LangDetectException or return unreliable codes. Detection is
    informational today — it is logged to make cross-lingual behaviour
    observable — and provides the hook for reintroducing per-language text
    search configs if 'simple' recall ever proves insufficient.
    """
    try:
        from langdetect import DetectorFactory, detect
        from langdetect.lang_detect_exception import LangDetectException

        # Deterministic results for repeated identical queries
        DetectorFactory.seed = 0
        return detect(query_text)
    except LangDetectException:
        return None
    except ImportError:
        logger.warning("langdetect not installed — skipping query language detection")
        return None


def _bm25_search(query_text: str, user_id: int, top_k: int) -> list[RetrievalResult]:
    """PostgreSQL full-text search using tsvector + ts_rank.

    Uses raw SQL because text_search is a PostgreSQL generated column
    not known to the Django ORM.

    Language handling: both the stored column and websearch_to_tsquery()
    use the 'simple' config (BM25_LANGUAGE), so tokens are matched literally
    with no stemming/stopword filtering. A French-config column previously
    stemmed/stop-filtered English queries into zero matches. The detected
    query language is logged only.

    Matching semantics: websearch_to_tsquery() ANDs its terms, which under
    'simple' (no stopword removal) makes natural-language questions miss on
    function words ("what", "est-ce", "de"...). Queries are therefore split
    into word tokens and joined with OR before reaching websearch_to_tsquery()
    — it stays safe on untrusted input (each token is reduced to plain word
    characters) and ts_rank still favours chunks matching more terms. Phrase
    ("...") and -exclude operators are no longer available.
    """
    from django.db import connection

    if not query_text or not query_text.strip():
        return []

    detected = _detect_language(query_text)
    logger.info(f"BM25 query language detected: {detected or 'unknown'}")

    match_query = " OR ".join(re.findall(r"\w+", query_text, re.UNICODE))
    if not match_query:
        return []

    sql = f"""
        SELECT c.id, ts_rank(c.text_search, websearch_to_tsquery('{BM25_LANGUAGE}', %s)) AS rank
        FROM rag_chunk c
        JOIN rag_document d ON c.document_id = d.id
        WHERE d.owner_id = %s
          AND d.status = 'ready'
          AND c.text_search @@ websearch_to_tsquery('{BM25_LANGUAGE}', %s)
        ORDER BY rank DESC
        LIMIT %s
    """

    with connection.cursor() as cursor:
        cursor.execute(sql, [match_query, user_id, match_query, top_k])
        rows = cursor.fetchall()

    chunk_ids = [row[0] for row in rows]
    scores = {row[0]: row[1] for row in rows}

    if not chunk_ids:
        return []

    chunks = Chunk.objects.select_related("document").filter(id__in=chunk_ids)
    chunk_map = {c.id: c for c in chunks}

    results = [
        RetrievalResult(chunk=chunk_map[cid], score=scores[cid])
        for cid in chunk_ids
        if cid in chunk_map
    ]

    logger.info(f"BM25 search returned {len(results)} results")
    return results


# ---------------------------------------------------------------------------
# Reciprocal Rank Fusion (RRF)
# ---------------------------------------------------------------------------

def _rrf_fuse(
    ranked_lists: list[list[RetrievalResult]],
    k: int = RRF_K,
    final_k: int = TOP_K,
) -> list[RetrievalResult]:
    """Combine multiple ranked lists using Reciprocal Rank Fusion."""
    chunk_scores: dict[int, float] = {}
    chunk_map: dict[int, Chunk] = {}

    for ranked_list in ranked_lists:
        for rank, result in enumerate(ranked_list, start=1):
            cid = result.chunk.id
            chunk_scores[cid] = chunk_scores.get(cid, 0.0) + 1.0 / (k + rank)
            chunk_map[cid] = result.chunk

    sorted_ids = sorted(chunk_scores, key=lambda cid: chunk_scores[cid], reverse=True)[:final_k]

    results = [
        RetrievalResult(chunk=chunk_map[cid], score=chunk_scores[cid])
        for cid in sorted_ids
    ]

    logger.info(f"RRF fused {sum(len(r) for r in ranked_lists)} total results into {len(results)}")
    return results


# ---------------------------------------------------------------------------
# Cross-encoder reranking
# ---------------------------------------------------------------------------

def _rerank(
    question: str, candidates: list[RetrievalResult], top_k: int
) -> list[RetrievalResult]:
    """Re-score candidate chunks with a cross-encoder model."""
    if not candidates:
        return []

    reranker = _get_reranker()

    pairs = [(question, c.chunk.text) for c in candidates]
    scores = reranker.predict(pairs)

    for result, score in zip(candidates, scores):
        result.score = float(score)

    candidates.sort(key=lambda r: r.score, reverse=True)
    results = candidates[:top_k]

    logger.info(f"Reranked {len(candidates)} candidates, kept top {len(results)}")
    return results


# ---------------------------------------------------------------------------
# Main retrieval entry point
# ---------------------------------------------------------------------------

def retrieve_relevant_chunks(
    question: str,
    user_id: int,
    top_k: int = TOP_K,
    conversation_history: list | None = None,
) -> list:
    """Full hybrid retrieval pipeline.

    Steps:
      0. (Optional) Contextualization — rewrite follow-up questions into a
         self-contained search query using ``conversation_history`` (a list
         of {"role", "content"} dicts, most recent first). The ORIGINAL
         question is kept for cross-encoder reranking: the reranker must
         judge relevance to what the user actually asked, and rewrites can
         over-specify or drift.
      1. (Optional) Query expansion
      2. Query-type detection (broad/narrow) for dynamic top_k
      3. Vector search
      4. BM25 search
      5. RRF fusion
      6. (Optional) Cross-encoder reranking
      7. Threshold filter
    """
    # --- Step 0: Conversational query rewriting ---
    # Everything downstream of retrieval input quality (broad/narrow keyword
    # detection, E5 embedding, BM25 tokens) works on the standalone rewrite;
    # "il" or "et le deuxieme point ?" are useless as search keys.
    search_query = _contextualize_query(question, conversation_history)

    # --- Step 1-2: Query-type detection, then optional query expansion ---
    broad = _is_broad_query(search_query)
    effective_top_k = BROAD_QUERY_TOP_K if broad else top_k
    effective_rerank_top_k = BROAD_QUERY_RERANK_TOP_K if broad else RERANK_TOP_K

    # Expansion is a blocking LLM call (up to 30s) — only pay that cost for
    # broad/summary queries; narrow/factual queries embed the raw question.
    # E5 models require the "query: " prefix on every query-side string;
    # passages are embedded with "passage: " at ingestion time.
    if ENABLE_QUERY_EXPANSION and broad:
        query_variants = _expand_query(search_query)
        model = _get_embedding_model()
        avg_embedding = np.mean(
            model.encode(
                [f"query: {v}" for v in query_variants], convert_to_numpy=True
            ),
            axis=0,
        )
        query_embedding = avg_embedding.tolist()
    else:
        model = _get_embedding_model()
        query_embedding = model.encode(
            [f"query: {search_query}"], convert_to_numpy=True
        )[0].tolist()

    # --- Steps 3-5: Retrieve + fuse ---
    mode = RETRIEVAL_MODE.lower()

    # Use more candidates for broad queries
    vec_top_k = VECTOR_TOP_K if not broad else VECTOR_TOP_K + 4
    bm25_top_k = BM25_TOP_K if not broad else BM25_TOP_K + 4

    if mode == "hybrid":
        # Vector search and BM25 are independent Postgres queries — run them
        # concurrently instead of paying the sum of both latencies.
        with ThreadPoolExecutor(max_workers=2) as ex:
            vec_future = ex.submit(_vector_search, query_embedding, user_id, vec_top_k)
            bm25_future = ex.submit(_bm25_search, search_query, user_id, bm25_top_k)
            vec_results = vec_future.result()
            bm25_results = bm25_future.result()
        candidates = _rrf_fuse([vec_results, bm25_results], final_k=effective_top_k)
    elif mode == "bm25":
        candidates = _bm25_search(search_query, user_id, effective_top_k)
    else:
        candidates = _vector_search(query_embedding, user_id, effective_top_k)

    # --- Step 6: Reranking ---
    # Scored against the ORIGINAL question, not the contextualized rewrite.
    reranked = False
    if ENABLE_RERANKING and len(candidates) > 1:
        results = _rerank(question, candidates, effective_rerank_top_k)
        reranked = True
    else:
        results = candidates[:effective_top_k]

    # --- Step 7: Threshold filter ---
    # result.score semantics depend on which stage produced the final ranking,
    # so each stage gets its own threshold:
    #   reranked          -> cross-encoder logits   -> RERANK_THRESHOLD
    #   hybrid, unranked  -> fused RRF scores       -> RRF_THRESHOLD
    #                     (default 0.0 = rely on final_k rank cutoff)
    #   pure vector       -> cosine similarity      -> SIMILARITY_THRESHOLD
    #   bm25-only         -> ts_rank, not comparable to any of the above ->
    #                        no score filtering, rank cutoff only
    if reranked:
        threshold, stage = RERANK_THRESHOLD, "rerank"
    elif mode == "hybrid":
        threshold, stage = RRF_THRESHOLD, "rrf"
    elif mode == "bm25":
        threshold, stage = None, "bm25"
    else:
        threshold, stage = SIMILARITY_THRESHOLD, "vector"

    before_count = len(results)
    if threshold is not None:
        # Fail-open guard for the rerank stage: the default cross-encoder
        # (ms-marco-MiniLM) is English-only, so (query, French passage) pairs
        # can score far below RERANK_THRESHOLD across the board. Emptying the
        # result list there reproduces exactly the "zero results despite
        # relevant chunks" bug — keep the reranker's ordering instead.
        if (
            reranked
            and results
            and all(r.score < threshold for r in results)
        ):
            logger.warning(
                "Reranker rejected all %d candidates (max logit %.2f < %.2f); "
                "keeping reranker order rather than dropping every result",
                len(results),
                max(r.score for r in results),
                threshold,
            )
        else:
            results = [r for r in results if r.score >= threshold]

    query_type = "broad" if broad else "narrow"
    logger.info(
        f"Retrieved {len(results)} chunks for user {user_id} "
        f"(mode={mode}, query={query_type}, reranking={'on' if ENABLE_RERANKING else 'off'}, "
        f"filter_stage={stage}, threshold={threshold}, "
        f"dropped={before_count - len(results)})"
    )
    return results
