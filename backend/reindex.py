"""
Re-index documents with the current chunking parameters.

By default, processes ready documents for ALL owners.
Use --owner-id to restrict the run to a single user's documents.

Usage:
    cd backend
    ..\venv\Scripts\python.exe reindex.py                # all owners
    ..\venv\Scripts\python.exe reindex.py --owner-id 1   # single owner
"""
import argparse
import os
import sys
import time

# Setup Django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import django
django.setup()

from django.db import connection
from rag.models import Document, Chunk
from rag.services.ingestion import extract_text, generate_embeddings, _count_tokens
from rag.services.chunking import get_chunks
from rag.services.config import BULK_CREATE_BATCH_SIZE


def reindex_document(doc):
    print(f"\n{'='*60}")
    print(f"Re-indexing: {doc.title} (id={doc.id})")
    print(f"{'='*60}")

    # Extract text
    t0 = time.time()
    text = extract_text(doc.file.path, doc.file_type)
    t_extract = time.time() - t0
    print(f"  Text extraction: {len(text)} chars, {t_extract:.1f}s")

    # Delete old chunks
    old_count = Chunk.objects.filter(document=doc).count()
    Chunk.objects.filter(document=doc).delete()
    print(f"  Deleted {old_count} old chunks")

    # Chunk with new parameters
    t0 = time.time()
    raw_chunks = get_chunks(text)
    t_chunk = time.time() - t0
    print(f"  Chunking: {len(raw_chunks)} chunks, avg {sum(len(c['text']) for c in raw_chunks) / len(raw_chunks):.0f} chars, {t_chunk:.1f}s")

    # Show a few sample chunk sizes
    sizes = [len(c["text"]) for c in raw_chunks]
    print(f"  Chunk sizes: min={min(sizes)}, max={max(sizes)}, median={sorted(sizes)[len(sizes)//2]}")

    # Generate embeddings
    texts = [c["text"] for c in raw_chunks]
    t0 = time.time()
    embeddings = generate_embeddings(texts)
    t_embed = time.time() - t0
    print(f"  Embedding: shape {embeddings.shape}, {t_embed:.1f}s")

    # Bulk insert
    t0 = time.time()
    chunk_objects = [
        Chunk(
            document=doc,
            text=raw_chunk["text"],
            position=raw_chunk["position"],
            token_count=_count_tokens(raw_chunk["text"]),
            embedding=embeddings[i].tolist(),
        )
        for i, raw_chunk in enumerate(raw_chunks)
    ]
    Chunk.objects.bulk_create(chunk_objects, batch_size=BULK_CREATE_BATCH_SIZE)
    t_insert = time.time() - t0

    doc.chunk_count = len(chunk_objects)
    doc.status = Document.Status.READY
    doc.save()

    total = t_chunk + t_embed + t_insert
    print(f"  Insert: {len(chunk_objects)} chunks, {t_insert:.1f}s")
    print(f"  Total pipeline: {total:.1f}s")


def main():
    parser = argparse.ArgumentParser(
        description="Re-index ready documents with the current chunking parameters."
    )
    parser.add_argument(
        "--owner-id",
        type=int,
        default=None,
        help="Only re-index documents owned by this user id. "
        "If omitted, documents for ALL owners are processed.",
    )
    args = parser.parse_args()

    docs = Document.objects.filter(status="ready")
    owner_scope = "all owners"
    if args.owner_id is not None:
        docs = docs.filter(owner_id=args.owner_id)
        owner_scope = f"owner_id={args.owner_id}"

    print(f"Scope: {owner_scope}")
    print(f"Found {docs.count()} documents to re-index")

    for doc in docs:
        reindex_document(doc)

    # Verify
    verify_docs = Document.objects.all()
    if args.owner_id is not None:
        verify_docs = verify_docs.filter(owner_id=args.owner_id)

    print(f"\n{'='*60}")
    print("Verification:")
    total_chunks = Chunk.objects.filter(document__in=verify_docs).count()
    print(f"  Total chunks in DB (scope): {total_chunks}")
    for doc in verify_docs:
        print(f"  {doc.title}: {doc.chunk_count} chunks")


if __name__ == "__main__":
    main()
