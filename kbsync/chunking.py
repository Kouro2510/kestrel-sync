"""Chunk accounting for OpenAI's static chunking strategy.

Neither OpenAI nor Gemini reports how many chunks a file produced, so we
count locally and apply the same sliding-window rule
(window = chunk_size, step = chunk_size - overlap).
"""

from __future__ import annotations

import math
from functools import lru_cache


def estimate_chunks(n_tokens: int, chunk_size: int, overlap: int) -> int:
    if n_tokens <= 0:
        return 0
    if n_tokens <= chunk_size:
        return 1
    return math.ceil((n_tokens - overlap) / (chunk_size - overlap))


@lru_cache(maxsize=1)
def _encoder():
    try:
        import tiktoken

        return tiktoken.get_encoding("o200k_base")
    except Exception:  # offline or tokenizer unavailable: fall back to a heuristic
        return None


def count_tokens(text: str, provider: str = "openai") -> int:
    """Count in the unit each provider chunks by: Gemini's white-space chunker
    counts whitespace-separated words, OpenAI counts tokenizer tokens."""
    if provider == "gemini":
        return len(text.split())
    enc = _encoder()
    if enc is None:
        return max(1, len(text) // 4)
    return len(enc.encode(text))
