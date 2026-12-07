"""Knowledge-base backends. Both expose the same methods:
list_remote, upload, remove, wait_until_processed, ask."""

from __future__ import annotations

from ..config import Settings


def make_store(settings: Settings):
    args = (
        settings.api_key,
        settings.store_id,
        settings.store_name,
        settings.chunk_size,
        settings.chunk_overlap,
    )
    if settings.provider == "gemini":
        from .gemini_store import GeminiStore

        return GeminiStore(*args)
    from .openai_store import OpenAIStore

    return OpenAIStore(*args)
