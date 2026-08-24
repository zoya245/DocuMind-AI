import json
import logging
import re
import time
from typing import List

from rag.services.config import (
    CHUNK_MAX_SIZE,
    CHUNK_MIN_SIZE,
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    USE_LLM_CHUNKING,
)

logger = logging.getLogger(__name__)

CHUNKING_PROMPT = """You are a text chunking assistant. Your task is to split the following text into meaningful, semantically coherent chunks.

Rules:
1. Each chunk should be {min_size}-{max_size} characters long
2. Each chunk must be self-contained and make sense on its own
3. Split at natural topic boundaries (new ideas, sections, or arguments)
4. Preserve ALL original text — do not summarize, paraphrase, or omit anything
5. Keep related sentences together in the same chunk
6. If a sentence is too long to fit in one chunk, place it at the start of the next chunk

Return ONLY a JSON array of objects, no other text:
[{{"text": "First chunk..."}}, {{"text": "Second chunk..."}}]

Text to chunk:
{text}"""

# ---------------------------------------------------------------------------
# Splitting patterns — ordered coarsest → finest
# ---------------------------------------------------------------------------

# Section headers (e.g., "III.", "1.", "A.", "## Heading", "BULLETIN OFFICIEL")
_SECTION_HEADER_RE = re.compile(
    r"(?:^|\n)\s*(?:"                    # start of line
    r"(?:I{1,3}V?|VI{0,3}|IX|X)\.\s"   # Roman numerals: I. II. III. IV. V. ...
    r"|(?:\d{1,2})\.\s"                 # numbered: 1. 2. 3.
    r"|(?:[A-Z]{1,4})\.\s"              # letters: A. B. C. AB.
    r"|(?:#{1,4})\s+"                   # markdown: # ## ### ####
    r"|(?:BULLETIN\s+OFFICIEL)"         # bulletin header
    r")"
)

# Sentence boundaries — handles French punctuation: . ! ? ; and : 
_SENTENCE_RE = re.compile(
    r"(?<=[.!?;:])\s+"                  # after . ! ? ; : followed by whitespace
    r"(?=[A-Z\d\"\«\'])"               # before uppercase, digit, quote, or guillemet
)

_PARAGRAPH_RE = re.compile(r"\n\s*\n")


def _split_by(text: str, pattern: re.Pattern) -> List[str]:
    """Split text by a regex pattern, preserving non-empty pieces."""
    parts = pattern.split(text)
    return [p.strip() for p in parts if p.strip()]


def _recursive_split(text: str, target_size: int) -> List[str]:
    """Recursively split text into chunks of at most target_size characters.

    Tries paragraph → sentence → whitespace → character boundaries.
    """
    if len(text) <= target_size:
        return [text]

    delimiters = [
        _PARAGRAPH_RE,
        _SENTENCE_RE,
        re.compile(r"\s+"),
    ]

    for delim in delimiters:
        pieces = _split_by(text, delim)
        if len(pieces) > 1:
            result: List[str] = []
            for piece in pieces:
                if len(piece) <= target_size:
                    result.append(piece)
                else:
                    result.extend(_recursive_split(piece, target_size))
            return result

    # Last resort: hard character split
    result = []
    for i in range(0, len(text), target_size):
        result.append(text[i : i + target_size])
    return result


def _merge_pieces(pieces: List[str], target_size: int) -> List[str]:
    """Merge consecutive small pieces into chunks of up to target_size."""
    merged: List[str] = []
    buffer = ""
    for piece in pieces:
        candidate = (buffer + " " + piece).strip() if buffer else piece
        if len(candidate) <= target_size:
            buffer = candidate
        else:
            if buffer:
                merged.append(buffer)
            buffer = piece
    if buffer:
        merged.append(buffer)
    return merged


def _split_at_section_headers(text: str) -> List[str]:
    """Split text at section header boundaries.

    Returns a list of (header, body) tuples where the header line is
    preserved and prepended to the body. This keeps section headers
    attached to their content rather than isolated in separate chunks.
    """
    # Find all section header positions
    headers = list(_SECTION_HEADER_RE.finditer(text))
    if not headers:
        return [text]

    parts: List[str] = []
    prev_end = 0

    for match in headers:
        # Include any text between previous header and this one
        start = match.start()
        if start > prev_end:
            body = text[prev_end:start].strip()
            if body:
                parts.append(body)
        prev_end = start

    # Remaining text after last header
    remaining = text[prev_end:].strip()
    if remaining:
        parts.append(remaining)

    return parts


def chunk_text(text: str) -> List[dict]:
    """Split text into semantically-aware chunks.

    Strategy (structure-aware recursive text splitter):
      1. Split at section header boundaries to preserve structural context
      2. Within each section, split by paragraph boundaries
      3. Exceeding paragraphs → split by sentence boundaries
      4. Exceeding sentences → split by whitespace
      5. Merge small adjacent fragments up to CHUNK_SIZE
      6. Apply overlap: prepend tail of previous chunk to next chunk
    """
    logger.info(
        f"[CHUNK] Starting structure-aware chunking "
        f"(target={CHUNK_SIZE}, min={CHUNK_MIN_SIZE}, overlap={CHUNK_OVERLAP})"
    )

    # Step 1: Split at section headers (keeps headers attached to content)
    sections = _split_at_section_headers(text)

    # Step 2-4: Within each section, recursive split by paragraph → sentence → whitespace
    raw_pieces: List[str] = []
    for section in sections:
        raw_pieces.extend(_recursive_split(section, CHUNK_SIZE))

    # Step 5: Merge small fragments
    merged = _merge_pieces(raw_pieces, CHUNK_SIZE)

    # Step 6: Apply overlap
    if CHUNK_OVERLAP > 0 and len(merged) > 1:
        overlapped: List[str] = [merged[0]]
        for i in range(1, len(merged)):
            prev = merged[i - 1]
            overlap_text = prev[-CHUNK_OVERLAP:]
            space = overlap_text.rfind(" ")
            if space > 0:
                overlap_text = overlap_text[space + 1 :]
            overlapped.append(overlap_text + " " + merged[i])
        merged = overlapped

    # Filter out chunks too small to be useful
    chunks = [
        {"text": piece}
        for piece in merged
        if len(piece.strip()) >= CHUNK_MIN_SIZE
    ]

    if not chunks and merged:
        chunks = [{"text": merged[0]}]

    for i, chunk in enumerate(chunks):
        chunk["position"] = i

    avg_size = sum(len(c["text"]) for c in chunks) / len(chunks) if chunks else 0
    logger.info(
        f"[CHUNK] Structure-aware chunking complete: {len(chunks)} chunks, "
        f"average size: {avg_size:.0f} characters"
    )
    return chunks


def get_chunks(text: str) -> List[dict]:
    if USE_LLM_CHUNKING:
        return llm_chunk_text(text)
    return chunk_text(text)


# ---------------------------------------------------------------------------
# LLM-based chunking (unchanged, used when USE_LLM_CHUNKING=True)
# ---------------------------------------------------------------------------

def split_into_paragraphs(text: str) -> List[str]:
    paragraphs = _PARAGRAPH_RE.split(text)
    return [p.strip() for p in paragraphs if p.strip()]


def group_into_batches(paragraphs: List[str], max_chars: int = 2000) -> List[str]:
    batches = []
    current = []
    current_len = 0

    for para in paragraphs:
        para_len = len(para)
        if current_len + para_len > max_chars and current:
            batches.append("\n\n".join(current))
            current = [para]
            current_len = para_len
        else:
            current.append(para)
            current_len += para_len

    if current:
        batches.append("\n\n".join(current))

    return batches


def call_llm_chunking(text: str) -> str:
    prompt = CHUNKING_PROMPT.format(
        min_size=CHUNK_MIN_SIZE,
        max_size=CHUNK_MAX_SIZE,
        text=text,
    )

    from rag.services.llm import query_llm

    return query_llm(prompt, timeout=120)


def parse_chunks_from_response(response: str) -> List[dict]:
    json_match = re.search(r"\[.*\]", response, re.DOTALL)
    if not json_match:
        logger.warning("No JSON array found in LLM response")
        return []

    try:
        chunks = json.loads(json_match.group())
        return [{"text": c["text"].strip()} for c in chunks if c.get("text", "").strip()]
    except (json.JSONDecodeError, KeyError) as e:
        logger.warning(f"Failed to parse JSON from LLM response: {e}")
        return []


def post_process_chunks(chunks: List[dict]) -> List[dict]:
    if not chunks:
        return chunks

    merged = []
    buffer_text = ""

    for chunk in chunks:
        text = chunk["text"]
        if len(text) < CHUNK_MIN_SIZE:
            buffer_text += " " + text if buffer_text else text
        else:
            if buffer_text:
                text = buffer_text + " " + text
                buffer_text = ""
            if len(text) > CHUNK_MAX_SIZE:
                mid = len(text) // 2
                split_at = text.rfind(". ", mid - 100, mid + 100)
                if split_at == -1:
                    split_at = mid
                else:
                    split_at += 2
                merged.append({"text": text[:split_at].strip()})
                text = text[split_at:].strip()
            merged.append({"text": text})

    if buffer_text:
        if merged:
            merged[-1]["text"] = merged[-1]["text"] + " " + buffer_text
        else:
            merged.append({"text": buffer_text})

    return merged


def llm_chunk_text(text: str) -> List[dict]:
    logger.info("Starting LLM-based chunking")

    paragraphs = split_into_paragraphs(text)
    batches = group_into_batches(paragraphs, max_chars=2000)
    logger.info(f"[CHUNK] Split text into {len(batches)} batches for LLM chunking")

    all_chunks = []
    for i, batch in enumerate(batches):
        batch_start = time.time()
        logger.info(f"[CHUNK] Processing batch {i+1}/{len(batches)} ({len(batch)} chars)")
        try:
            response = call_llm_chunking(batch)
            chunks = parse_chunks_from_response(response)
            batch_elapsed = time.time() - batch_start
            if chunks:
                all_chunks.extend(chunks)
                logger.info(
                    f"[CHUNK] Batch {i+1}/{len(batches)}: {len(chunks)} chunks from LLM, "
                    f"elapsed {batch_elapsed:.3f}s"
                )
            else:
                logger.warning(
                    f"[CHUNK] Batch {i+1}/{len(batches)} returned no valid chunks from LLM "
                    f"(elapsed {batch_elapsed:.3f}s), using fixed-size fallback"
                )
                all_chunks.extend(_fixed_size_fallback(batch))
        except Exception as e:
            batch_elapsed = time.time() - batch_start
            logger.error(
                f"[CHUNK] LLM chunking failed for batch {i+1}/{len(batches)} "
                f"(elapsed {batch_elapsed:.3f}s): {e}"
            )
            all_chunks.extend(_fixed_size_fallback(batch))

    result = post_process_chunks(all_chunks)

    for i, chunk in enumerate(result):
        chunk["position"] = i

    avg_size = sum(len(c["text"]) for c in result) / len(result) if result else 0
    logger.info(
        f"[CHUNK] LLM chunking complete: {len(result)} chunks, average size: {avg_size:.0f} characters"
    )
    return result


def _fixed_size_fallback(text: str) -> List[dict]:
    """Hard character-split fallback used only when LLM chunking fails mid-batch."""
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        piece = text[start:end]
        if piece.strip():
            chunks.append({"text": piece.strip()})
        start += CHUNK_SIZE - CHUNK_OVERLAP
    return chunks
