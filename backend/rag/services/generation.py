import logging

from rag.services.config import (
    ENABLE_RERANKING,
    RAG_SIMILARITY_THRESHOLD,
    RETRIEVAL_MODE,
)
from rag.services.llm import query_llm_streaming
from rag.services.retrieval import retrieve_relevant_chunks

logger = logging.getLogger(__name__)


def _has_relevant_context(sources: list) -> bool:
    """Decide whether retrieved chunks are relevant enough for RAG answering.

    Retrieval counts as "no relevant context found" when it returned nothing,
    or when the top chunk's similarity score is below RAG_SIMILARITY_THRESHOLD.

    Score semantics depend on which retrieval stage produced the final ranking
    (see rag/services/retrieval.py step 7): RAG_SIMILARITY_THRESHOLD lives on
    the cosine-similarity 0-1 scale, so it is enforced only when the final
    scores are raw cosine similarities (pure vector mode, reranking inactive).
    Other stages (RRF fusion, cross-encoder logits, BM25 ts_rank) already apply
    their own calibrated thresholds inside retrieval; for those, any surviving
    chunk counts as relevant and the RAG prompt's ignore-if-irrelevant
    instruction acts as the second safety net.
    """
    if not sources:
        return False

    # Reranking only runs when there is more than one candidate, so a single
    # result always carries a raw cosine score even with ENABLE_RERANKING on.
    reranked = ENABLE_RERANKING and len(sources) > 1
    if RETRIEVAL_MODE.lower() == "vector" and not reranked:
        return sources[0].score >= RAG_SIMILARITY_THRESHOLD
    return True


def assemble_prompt(question: str, context_chunks: list) -> str:
    context_parts = []
    for i, result in enumerate(context_chunks, 1):
        context_parts.append(
            f"[Source {i}] ({result.chunk.document.title}, "
            f"position {result.chunk.position}):\n"
            f"{result.chunk.text}"
        )

    context = "\n\n".join(context_parts)

    return f"""You are a helpful assistant that answers questions strictly based on the provided context.

Rules:
- Answer using ONLY the information found in the context below. Do not use outside knowledge or make assumptions beyond what is stated.
- If the provided context is not actually relevant to answering the question, ignore it and answer using your own knowledge instead. Never tell the user the context was irrelevant — just answer naturally.
- Always cite your sources by referring to [Source N] immediately after the relevant statement (not just at the end).
- If the context contains partial information, answer with what is available and explicitly state what is missing or not covered.
- If multiple sources agree, cite all of them, e.g. [Source 1][Source 3]. If sources conflict, point out the discrepancy and cite each side.
- Only say "I don't have enough information to answer this question" if the context contains absolutely nothing relevant to the question.
- When results include tables or numerical data, reproduce the key numbers and findings accurately — do not round, estimate, or paraphrase figures.
- Answer in the same language as the question.

Anti-hallucination guardrails:
- NEVER claim completeness. Do NOT use phrases like "the document provides", "according to the document, these are all the...", "the document covers X and Y", or "tous les pays mentionnés". If you have found specific items, list ONLY those items and say "les éléments trouvés dans le contexte sont les suivants :".
- NEVER mix answering and disclaiming in the same sentence. If you cannot fully answer, FIRST give what you have, then in a separate paragraph explain what is missing.
- NEVER invent statistics, percentages, names, or mechanisms that are not present in the sources. If the context says "X pays", you must list the EXACT pays named in the text, not extrapolate.
- NEVER synthesize across sources to create a summary the sources individually do not contain. Each claim must trace directly to one or more specific [Source N].
- NEVER use hedging language like "il est probable que" or "on peut supposer" — only state what the sources explicitly confirm.
- If the context contains a list of named items (countries, laws, sectors, etc.), reproduce the EXACT list from the text. Do not abbreviate, round, or add items that appear elsewhere in the document but not in the cited source.

Formatting:
- Always format your entire response in valid Markdown.
- Use headings (##) to organize longer answers, bullet points or numbered lists for multiple items, and Markdown tables when presenting structured/tabular data.
- Use **bold** for key terms or figures, and inline code formatting for identifiers, codes, or technical values where appropriate.
- Keep paragraphs short and scannable.

Context:
{context}

Question: {question}

Answer (in Markdown):
"""


def assemble_fallback_prompt(question: str) -> str:
    """Plain general-knowledge prompt used when retrieval found nothing relevant.

    Deliberately contains no context block and no mention that a search
    was attempted.
    """
    return f"""You are a helpful assistant answering the user's question directly using your own knowledge.

Rules:
- Answer the question directly and accurately.
- If you are uncertain or lack the information needed, say so honestly instead of inventing facts.
- Answer in the same language as the question.

Formatting:
- Always format your entire response in valid Markdown.
- Use headings (##) to organize longer answers, bullet points or numbered lists for multiple items, and Markdown tables when presenting structured/tabular data.
- Use **bold** for key terms or figures.
- Keep paragraphs short and scannable.

Question: {question}

Answer (in Markdown):
"""


def query_llm_stream(prompt: str):
    """Stream answer tokens from Groq, with logging on failure."""
    try:
        yield from query_llm_streaming(prompt)
    except Exception as e:
        logger.error(
            f"Groq generation failed (model call, prompt_chars={len(prompt)}): {e}"
        )
        raise


def generate_answer(
    question: str, user_id: int, conversation_history: list | None = None
):
    """Answer a question via RAG, falling back to general knowledge.

    ``conversation_history`` is an optional list of {"role", "content"}
    dicts (most recent first) used only to contextualize retrieval — the
    answer prompt itself always sees the original question unchanged.

    Yields (token, sources, used_rag_context) tuples:
      - used_rag_context=True  -> answer grounded in the retrieved chunks
      - used_rag_context=False -> no relevant context was found; the answer
        comes from the model's general knowledge (sources list is empty)
    """
    sources = retrieve_relevant_chunks(
        question, user_id, conversation_history=conversation_history
    )
    used_rag_context = _has_relevant_context(sources)

    if used_rag_context:
        logger.info(
            f"Query path: RAG context (user_id={user_id}, chunks={len(sources)}, "
            f"top_score={sources[0].score:.4f})"
        )
        prompt = assemble_prompt(question, sources)
        for token in query_llm_stream(prompt):
            yield token, sources, True
    else:
        top_score = f"{sources[0].score:.4f}" if sources else "n/a"
        logger.info(
            f"Query path: general-knowledge fallback (user_id={user_id}, "
            f"chunks={len(sources)}, top_score={top_score})"
        )
        prompt = assemble_fallback_prompt(question)
        for token in query_llm_stream(prompt):
            yield token, [], False
