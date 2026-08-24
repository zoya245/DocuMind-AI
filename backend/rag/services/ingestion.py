import logging
import time
from typing import List

import numpy as np

from rag.models import Chunk, Document
from rag.services.chunking import get_chunks
from rag.services.config import BULK_CREATE_BATCH_SIZE, EMBEDDING_BATCH_SIZE
from rag.services.thumbnails import generate_thumbnail

logger = logging.getLogger(__name__)


def _count_tokens(text: str) -> int:
    """Count tokens using the real embedding model tokenizer.

    SentenceTransformer exposes the underlying Hugging Face tokenizer via
    ``model.tokenizer``.  For multilingual subword models (e.g.
    intfloat/multilingual-e5-large), this produces noticeably higher counts
    than whitespace splitting — especially for French, which splits compound
    words and accented characters into multiple sub-tokens.

    Note: existing Chunk rows have stale ``token_count`` values (computed with
    the old whitespace method).  Re-run ``reindex.py`` to backfill them.
    """
    from rag.services.retrieval import _get_embedding_model
    model = _get_embedding_model()
    # encode returns token IDs; add_special_tokens=False to match raw chunk length
    ids = model.tokenizer.encode(text, add_special_tokens=False)
    return len(ids)


def extract_text(file_path: str, file_type: str) -> str:
    if file_type == "pdf":
        import fitz

        doc = fitz.open(file_path)
        total_pages = len(doc)
        logger.info(f"[EXTRACT] PDF has {total_pages} pages, using page.get_text() (plain text mode)")
        text_parts = []
        extraction_start = time.time()
        for page_num, page in enumerate(doc, start=1):
            page_start = time.time()
            text = page.get_text()
            page_elapsed = time.time() - page_start
            chars = len(text)
            if page_num <= 3 or page_num == total_pages or page_num % 25 == 0:
                logger.info(
                    f"[EXTRACT] Page {page_num}/{total_pages}: {chars} chars extracted, "
                    f"elapsed {page_elapsed:.3f}s"
                )
            if text.strip():
                text_parts.append(text)
        doc.close()
        total_extraction = time.time() - extraction_start
        raw_text = "\n\n".join(text_parts)
        raw_chars = len(raw_text)
        clean_text = raw_text.replace("\x00", "")
        nul_count = raw_chars - len(clean_text)
        if nul_count:
            logger.warning(f"[EXTRACT] Stripped {nul_count} NUL characters from extracted text")
        logger.info(
            f"[EXTRACT] Done: {len(text_parts)} pages with text, "
            f"{raw_chars} total chars, elapsed {total_extraction:.3f}s"
        )
        return clean_text
    else:
        with open(file_path, "r", encoding="utf-8") as f:
            return f.read().replace("\x00", "")


def generate_embeddings(texts: List[str]) -> np.ndarray:
    """Embed passage texts for indexing.

    E5 models are trained with a two-task prefix convention: indexed
    passages must be embedded as "passage: <text>" while search queries
    are embedded as "query: <text>" (see retrieval.py). Omitting the
    prefix silently degrades quality, most visibly for cross-lingual
    (English query / French document) retrieval.
    """
    from rag.services.retrieval import _get_embedding_model

    model = _get_embedding_model()
    if not texts:
        return np.empty((0, model.get_sentence_embedding_dimension()))

    all_embeddings = []
    for i in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = [f"passage: {t}" for t in texts[i : i + EMBEDDING_BATCH_SIZE]]
        batch_embeddings = model.encode(
            batch, show_progress_bar=False, convert_to_numpy=True
        )
        all_embeddings.append(batch_embeddings)
        logger.info(
            f"[EMBED] Encoded batch {i // EMBEDDING_BATCH_SIZE + 1}/"
            f"{(len(texts) + EMBEDDING_BATCH_SIZE - 1) // EMBEDDING_BATCH_SIZE} "
            f"({len(batch)} texts)"
        )

    embeddings = np.vstack(all_embeddings)
    logger.info(f"Generated embeddings with shape {embeddings.shape}")
    return embeddings


def store_chunks(document: Document, raw_chunks: list, embeddings: list) -> int:
    """Replace any existing chunks of ``document`` with ``raw_chunks``.

    Delete-before-insert makes ingestion idempotent: a Celery retry after a
    partial insert (or an accidental double dispatch) can no longer duplicate
    the document into the index. The (document, position) unique constraint on
    rag_chunk is the database-level backstop.
    """
    stale, _ = Chunk.objects.filter(document=document).delete()
    if stale:
        logger.info(f"[INSERT] Removed {stale} stale chunk(s) from a previous run")

    chunk_objects = [
        Chunk(
            document=document,
            text=raw_chunk["text"],
            position=raw_chunk["position"],
            token_count=_count_tokens(raw_chunk["text"]),
            embedding=embeddings[i],
        )
        for i, raw_chunk in enumerate(raw_chunks)
    ]
    Chunk.objects.bulk_create(chunk_objects, batch_size=BULK_CREATE_BATCH_SIZE)
    return len(chunk_objects)


def ingest_document(document_id: int):
    doc = Document.objects.get(id=document_id)
    logger.info(f"[INGEST] Starting ingestion for document: {doc.title}")

    # Best-effort card preview before any heavy work — thumbnails should
    # exist even if chunking/embedding fails further down.
    generate_thumbnail(doc)

    text = extract_text(doc.file.path, doc.file_type)

    if not text.strip():
        doc.status = Document.Status.ERROR
        doc.error_message = "Document contains no extractable text"
        doc.save()
        return

    logger.info(f"[CHUNK] Starting chunking ({len(text)} chars input)")
    chunk_start = time.time()
    raw_chunks = get_chunks(text)
    chunk_elapsed = time.time() - chunk_start
    logger.info(
        f"[CHUNK] Chunking complete: {len(raw_chunks)} chunks produced, "
        f"elapsed {chunk_elapsed:.3f}s"
    )

    texts = [c["text"] for c in raw_chunks]
    logger.info(f"[EMBED] Starting embedding for {len(texts)} chunks")
    embed_start = time.time()
    embeddings = generate_embeddings(texts)
    embed_elapsed = time.time() - embed_start
    logger.info(
        f"[EMBED] Embedding complete: shape {embeddings.shape}, "
        f"elapsed {embed_elapsed:.3f}s"
    )

    logger.info(f"[INSERT] Starting bulk insert for {len(raw_chunks)} chunks")
    insert_start = time.time()
    inserted = store_chunks(doc, raw_chunks, embeddings.tolist())
    insert_elapsed = time.time() - insert_start
    logger.info(
        f"[INSERT] All {inserted} chunks inserted, total elapsed {insert_elapsed:.3f}s"
    )

    doc.chunk_count = inserted
    doc.status = Document.Status.READY
    doc.save()

    total_elapsed = chunk_elapsed + embed_elapsed + insert_elapsed
    logger.info(
        f"[INGEST] Completed ingestion for {doc.title}: {inserted} chunks indexed. "
        f"Timing — chunking: {chunk_elapsed:.3f}s, embedding: {embed_elapsed:.3f}s, "
        f"insert: {insert_elapsed:.3f}s, total pipeline: {total_elapsed:.3f}s"
    )
