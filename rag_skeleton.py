"""
RAG Skeleton - Walking Skeleton for RAG Pipeline
Proves core RAG pipeline works end-to-end before building infrastructure.

Usage:
    python rag_skeleton.py <path_to_pdf>
"""

import json
import logging
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

import faiss
import numpy as np
import requests
import fitz  # PyMuPDF
from sentence_transformers import SentenceTransformer

# Configuration
CHUNK_SIZE = 500
CHUNK_OVERLAP = 50
TOP_K = 4
EMBEDDING_MODEL = "all-MiniLM-L6-v2"
OLLAMA_MODEL = "llama3.2:3b"
OLLAMA_BASE_URL = "http://localhost:11434"

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


@dataclass
class Chunk:
    text: str
    document: str
    position: int
    start_char: int
    end_char: int


@dataclass
class RetrievalResult:
    chunk: Chunk
    score: float


def extract_text_from_pdf(pdf_path: str) -> str:
    """Extract text from a PDF file."""
    logger.info(f"Extracting text from {pdf_path}")
    doc = fitz.open(pdf_path)
    text_parts = []

    for page_num in range(len(doc)):
        page = doc[page_num]
        text = page.get_text()
        if text.strip():
            text_parts.append(text)

    doc.close()
    full_text = "\n\n".join(text_parts)
    logger.info(f"Extracted {len(full_text)} characters from {len(text_parts)} pages")
    return full_text


def chunk_text(text: str, document_name: str) -> List[Chunk]:
    """Split text into overlapping chunks."""
    logger.info(f"Chunking text (size={CHUNK_SIZE}, overlap={CHUNK_OVERLAP})")
    chunks = []
    start = 0
    position = 0

    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        chunk_text_str = text[start:end]

        if chunk_text_str.strip():
            chunks.append(
                Chunk(
                    text=chunk_text_str,
                    document=document_name,
                    position=position,
                    start_char=start,
                    end_char=end,
                )
            )
            position += 1

        start += CHUNK_SIZE - CHUNK_OVERLAP

    avg_size = np.mean([len(c.text) for c in chunks]) if chunks else 0
    logger.info(f"Created {len(chunks)} chunks, average size: {avg_size:.0f} characters")
    return chunks


def generate_embeddings(
    chunks: List[Chunk], model: SentenceTransformer
) -> np.ndarray:
    """Generate embeddings for all chunks."""
    logger.info(f"Generating embeddings for {len(chunks)} chunks")
    texts = [c.text for c in chunks]
    embeddings = model.encode(texts, show_progress_bar=True, convert_to_numpy=True)
    logger.info(f"Generated embeddings with shape {embeddings.shape}")
    return embeddings


def build_faiss_index(embeddings: np.ndarray) -> faiss.Index:
    """Build a FAISS index for similarity search."""
    logger.info("Building FAISS index")
    dimension = embeddings.shape[1]
    index = faiss.IndexFlatIP(dimension)  # Inner product (cosine similarity with normalized vectors)

    # Normalize embeddings for cosine similarity
    faiss.normalize_L2(embeddings)
    index.add(embeddings)

    logger.info(f"FAISS index built with {index.ntotal} vectors of dimension {dimension}")
    return index


def retrieve(
    query: str,
    model: SentenceTransformer,
    index: faiss.Index,
    chunks: List[Chunk],
    top_k: int = TOP_K,
) -> List[RetrievalResult]:
    """Retrieve the most relevant chunks for a query."""
    query_embedding = model.encode([query], convert_to_numpy=True)
    faiss.normalize_L2(query_embedding)

    scores, indices = index.search(query_embedding, min(top_k, len(chunks)))

    results = []
    for score, idx in zip(scores[0], indices[0]):
        if idx >= 0:
            results.append(RetrievalResult(chunk=chunks[idx], score=float(score)))

    logger.info(f"Retrieved {len(results)} chunks")
    return results


def assemble_prompt(
    question: str, context_chunks: List[RetrievalResult]
) -> str:
    """Assemble the prompt for the LLM."""
    context_parts = []
    for i, result in enumerate(context_chunks, 1):
        context_parts.append(
            f"[Source {i}] ({result.chunk.document}, position {result.chunk.position}):\n"
            f"{result.chunk.text}"
        )

    context = "\n\n".join(context_parts)

    prompt = f"""You are a helpful assistant that answers questions based on the provided context. 
If the context does not contain enough information to answer the question, say "I don't have enough information to answer this question."
Always cite your sources by referring to [Source N] when using information from the context.

Context:
{context}

Question: {question}

Answer:"""

    return prompt


def query_ollama_streaming(
    prompt: str, model: str = OLLAMA_MODEL
) -> Tuple[str, float]:
    """Query Ollama API and stream the response."""
    logger.info(f"Querying Ollama model: {model}")

    url = f"{OLLAMA_BASE_URL}/api/generate"
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": True,
    }

    full_response = []
    ttft = None
    start_time = time.time()

    try:
        with requests.post(url, json=payload, stream=True) as response:
            response.raise_for_status()

            for line in response.iter_lines():
                if line:
                    chunk = json.loads(line)
                    token = chunk.get("response", "")
                    if token:
                        if ttft is None:
                            ttft = time.time() - start_time
                        print(token, end="", flush=True)
                        full_response.append(token)

                    if chunk.get("done"):
                        break

    except requests.exceptions.RequestException as e:
        logger.error(f"Error calling Ollama: {e}")
        raise

    print()  # Newline after streaming
    total_time = time.time() - start_time

    return "".join(full_response), ttft or 0.0


def display_sources(results: List[RetrievalResult]) -> None:
    """Display the source chunks used for the answer."""
    print("\n" + "=" * 60)
    print("Sources:")
    print("=" * 60)

    seen = set()
    for i, result in enumerate(results, 1):
        key = (result.chunk.document, result.chunk.position)
        if key not in seen:
            seen.add(key)
            excerpt = result.chunk.text[:200] + "..." if len(result.chunk.text) > 200 else result.chunk.text
            print(f"\n[Source {i}] Score: {result.score:.4f}")
            print(f"Document: {result.chunk.document}")
            print(f"Position: {result.chunk.position}")
            print(f"Excerpt: {excerpt}")


def main():
    if len(sys.argv) < 2:
        print("Usage: python rag_skeleton.py <path_to_pdf>")
        sys.exit(1)

    pdf_path = sys.argv[1]
    if not Path(pdf_path).exists():
        print(f"Error: File not found: {pdf_path}")
        sys.exit(1)

    # Step 1: Extract text
    print("\n" + "=" * 60)
    print("Step 1: Text Extraction")
    print("=" * 60)
    text = extract_text_from_pdf(pdf_path)

    # Step 2: Chunk text
    print("\n" + "=" * 60)
    print("Step 2: Text Chunking")
    print("=" * 60)
    document_name = Path(pdf_path).name
    chunks = chunk_text(text, document_name)

    # Step 3: Generate embeddings
    print("\n" + "=" * 60)
    print("Step 3: Embedding Generation")
    print("=" * 60)
    logger.info(f"Loading embedding model: {EMBEDDING_MODEL}")
    embedding_model = SentenceTransformer(EMBEDDING_MODEL)
    embeddings = generate_embeddings(chunks, embedding_model)

    # Step 4: Build FAISS index
    print("\n" + "=" * 60)
    print("Step 4: FAISS Index Construction")
    print("=" * 60)
    index = build_faiss_index(embeddings)

    # Step 5: Interactive query loop
    print("\n" + "=" * 60)
    print("RAG Pipeline Ready!")
    print("=" * 60)
    print(f"Document: {document_name}")
    print(f"Chunks: {len(chunks)}")
    print(f"Embedding model: {EMBEDDING_MODEL}")
    print(f"LLM model: {OLLAMA_MODEL}")
    print(f"Top-K: {TOP_K}")
    print("\nType your question (or 'quit' to exit):")
    print("-" * 60)

    while True:
        try:
            question = input("\nQuestion: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not question or question.lower() in ("quit", "exit", "q"):
            print("Goodbye!")
            break

        # Retrieve relevant chunks
        print("\nRetrieving relevant chunks...")
        results = retrieve(question, embedding_model, index, chunks)

        if not results:
            print("No relevant chunks found.")
            continue

        # Assemble prompt and query LLM
        prompt = assemble_prompt(question, results)
        print("\nGenerating answer...\n")

        answer, ttft = query_ollama_streaming(prompt)

        # Display sources
        display_sources(results)

        # Display metrics
        print("\n" + "=" * 60)
        print("Metrics:")
        print(f"  Time to first token: {ttft:.2f}s")
        print("=" * 60)


if __name__ == "__main__":
    main()
