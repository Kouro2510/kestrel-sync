"""Fetch published articles from the public Zendesk Help Center API."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import requests

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Article:
    id: str
    title: str
    html_url: str
    updated_at: str
    body: str


def _get(session: requests.Session, url: str, retries: int = 5) -> requests.Response:
    """GET with backoff on rate limits (429) and transient server errors."""
    for attempt in range(retries):
        resp = session.get(url, timeout=30)
        if resp.status_code == 429 or resp.status_code >= 500:
            wait = int(resp.headers.get("Retry-After") or 2**attempt)
            log.warning("HTTP %s from help center, retrying in %ss", resp.status_code, wait)
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp
    resp.raise_for_status()
    return resp


def fetch_articles(base_url: str, locale: str, limit: int = 0) -> list[Article]:
    """Return published articles, oldest first. limit=0 fetches all of them."""
    session = requests.Session()
    session.headers["User-Agent"] = "kb-sync/1.0"
    url: str | None = (
        f"{base_url}/api/v2/help_center/{locale}/articles.json"
        "?per_page=100&sort_by=created_at&sort_order=asc"
    )
    articles: list[Article] = []
    while url:
        data = _get(session, url).json()
        for raw in data.get("articles", []):
            if raw.get("draft") or not raw.get("body"):
                continue
            articles.append(
                Article(
                    id=str(raw["id"]),
                    title=raw["title"].strip(),
                    html_url=raw["html_url"],
                    updated_at=raw.get("updated_at") or "",
                    body=raw["body"],
                )
            )
            if limit and len(articles) >= limit:
                return articles
        url = data.get("next_page")
    return articles
