"""Benchmark Phase 1 ingestion steps on the 14 MB thesis PDF (no API/DB required)."""

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from rag.services.chunking import get_chunks
from rag.services.ingestion import extract_text, generate_embeddings

PDF = ROOT / "pfe_mohamed_belassal.pdf"


def main():
    print("=" * 60)
    print("  INGESTION BENCHMARK — Phase 1 optimizations")
    print(f"  PDF: {PDF.name} ({PDF.stat().st_size / 1024 / 1024:.2f} MB)")
    print("=" * 60)

    t0 = time.time()
    text = extract_text(str(PDF), "pdf")
    extract_elapsed = time.time() - t0
    print(f"\n[EXTRACT] {len(text):,} chars in {extract_elapsed:.2f}s")

    t1 = time.time()
    chunks = get_chunks(text)
    chunk_elapsed = time.time() - t1
    avg = sum(len(c["text"]) for c in chunks) / len(chunks) if chunks else 0
    print(f"[CHUNK]  {len(chunks)} chunks (avg {avg:.0f} chars) in {chunk_elapsed:.2f}s")

    t2 = time.time()
    texts = [c["text"] for c in chunks]
    embeddings = generate_embeddings(texts)
    embed_elapsed = time.time() - t2
    print(f"[EMBED]  shape {embeddings.shape} in {embed_elapsed:.2f}s")

    total = extract_elapsed + chunk_elapsed + embed_elapsed
    print(f"\n[TOTAL]  {total:.2f}s (extract + chunk + embed)")
    print("=" * 60)


if __name__ == "__main__":
    main()
