"""Runtime settings, read from environment variables (and .env when present)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

PROVIDERS = {
    # provider: (api key variables in priority order, default chat model,
    #            default chunk size / overlap, max chunk size)
    # Gemini counts whitespace-separated words and caps chunks at 512;
    # OpenAI counts tokenizer tokens and caps them at 4096.
    "gemini": (("GEMINI_API_KEY", "GOOGLE_API_KEY", "API_KEY"), "gemini-2.5-flash", 400, 80, 512),
    "openai": (("OPENAI_API_KEY", "API_KEY"), "gpt-4.1-mini", 600, 120, 4096),
}


@dataclass(frozen=True)
class Settings:
    provider: str
    api_key: str
    help_center_url: str
    locale: str
    max_articles: int  # 0 means "all published articles"
    out_dir: str
    store_id: str | None
    store_name: str
    chunk_size: int
    chunk_overlap: int
    model: str
    upload_workers: int


def _int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    return int(raw) if raw else default


def _detect_provider() -> str:
    explicit = os.getenv("PROVIDER", "").strip().lower()
    if explicit:
        if explicit not in PROVIDERS:
            raise SystemExit(f"PROVIDER must be one of: {', '.join(PROVIDERS)}")
        return explicit
    return "openai" if os.getenv("OPENAI_API_KEY") and not os.getenv("GEMINI_API_KEY") else "gemini"


def load_settings(require_api_key: bool = True) -> Settings:
    load_dotenv()
    provider = _detect_provider()
    key_vars, default_model, default_size, default_overlap, max_size = PROVIDERS[provider]
    # The take-home spec runs the image with `-e API_KEY=...`, so API_KEY works for either provider.
    api_key = next((os.environ[v].strip() for v in key_vars if os.getenv(v, "").strip()), "")
    if require_api_key and not api_key:
        raise SystemExit(f"Missing API key for {provider}: set one of {', '.join(key_vars)}.")

    settings = Settings(
        provider=provider,
        api_key=api_key,
        help_center_url=os.getenv("HELP_CENTER_URL", "https://support.optisigns.com").rstrip("/"),
        locale=os.getenv("HELP_CENTER_LOCALE", "en-us"),
        max_articles=_int("MAX_ARTICLES", 0),
        out_dir=os.getenv("OUT_DIR", "out"),
        store_id=(os.getenv("STORE_ID") or "").strip() or None,
        store_name=os.getenv("STORE_NAME", "optibot-kb"),
        chunk_size=_int("CHUNK_SIZE", default_size),
        chunk_overlap=_int("CHUNK_OVERLAP", default_overlap),
        model=os.getenv("CHAT_MODEL", default_model),
        upload_workers=_int("UPLOAD_WORKERS", 4 if provider == "gemini" else 8),
    )

    if not 100 <= settings.chunk_size <= max_size:
        raise SystemExit(f"CHUNK_SIZE must be between 100 and {max_size} for {provider}.")
    if not 0 <= settings.chunk_overlap <= settings.chunk_size // 2:
        raise SystemExit("CHUNK_OVERLAP must be between 0 and half of CHUNK_SIZE.")
    return settings
