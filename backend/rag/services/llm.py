"""Shared Groq API client.

All LLM calls (answer generation, query expansion, LLM-based chunking)
go through here so the model and sampling parameters stay consistent.
"""

import logging
import threading

logger = logging.getLogger(__name__)

_client = None
_client_lock = threading.Lock()


def _get_client():
    """Lazy, thread-safe singleton Groq client."""
    global _client
    if _client is not None:
        return _client
    with _client_lock:
        if _client is None:
            from groq import Groq

            from rag.services.config import GROQ_API_KEY

            if not GROQ_API_KEY:
                raise RuntimeError(
                    "GROQ_API_KEY is not set. Add it to your .env file "
                    "(get a key at https://console.groq.com/keys)."
                )
            _client = Groq(api_key=GROQ_API_KEY)
    return _client


def _create(prompt: str, stream: bool, timeout: int = 120):
    from rag.services.config import GROQ_GENERATION_TIMEOUT, GROQ_MAX_TOKENS, GROQ_MODEL

    return _get_client().chat.completions.create(
        model=GROQ_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=1,
        max_completion_tokens=GROQ_MAX_TOKENS,
        top_p=1,
        reasoning_effort="medium",
        stream=stream,
        stop=None,
        timeout=timeout if not stream else GROQ_GENERATION_TIMEOUT,
    )


def query_llm_streaming(prompt: str):
    """Yield answer tokens from the Groq chat API (SSE handled by the SDK).

    Raises RuntimeError if GROQ_API_KEY is missing; other API errors
    propagate to the caller.
    """
    for chunk in _create(prompt, stream=True):
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta.content
        if delta:
            yield delta


def query_llm(prompt: str, timeout: int = 120) -> str:
    """One-shot (non-streaming) Groq completion; returns the full text."""
    content = _create(prompt, stream=False, timeout=timeout).choices[0].message.content
    return content or ""


def _fallback_title(question: str, max_len: int = 60) -> str:
    """Truncate the question as a title when LLM generation fails."""
    text = " ".join(question.split())
    if len(text) <= max_len:
        return text or "New Chat"
    return text[:max_len].rsplit(" ", 1)[0].rstrip(",;: ") + "..."


def generate_conversation_title(question: str, answer: str = "") -> str:
    """Derive a short chat title from the opening exchange.

    Never raises — falls back to a truncated version of the question.
    """
    fallback = _fallback_title(question)
    try:
        excerpt = f"Question: {question}"
        if answer:
            excerpt += f"\n\nAnswer (excerpt): {answer[:1500]}"

        prompt = (
            "Generate a short, specific conversation title (3-6 words) that "
            "captures the main topic of this exchange. Reply in the same "
            "language as the question. Return ONLY the title text on one "
            "line — no quotes, no trailing punctuation, no explanation.\n\n"
            f"{excerpt}"
        )
        title = query_llm(prompt, timeout=30).strip()
        # Keep only the first non-empty line and strip wrapping chars/markdown
        for line in title.splitlines():
            line = line.strip().strip("\"'`* ").rstrip(".!?")
            if line:
                return line[:80]
    except Exception as e:
        logger.warning(f"Title generation failed, using question fallback: {e}")

    return fallback
