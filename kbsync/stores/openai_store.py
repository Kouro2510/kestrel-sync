"""OpenAI Vector Store backend.

The vector store itself is the sync state: every file carries `article_id`
and `content_hash` attributes, so the daily container needs no disk or
database of its own between runs.
"""

from __future__ import annotations

import logging
import time

from openai import NotFoundError, OpenAI

from ..converter import Doc
from ..delta import RemoteDoc

log = logging.getLogger(__name__)

TERMINAL_STATUSES = {"completed", "failed", "cancelled"}


class OpenAIStore:
    provider = "openai"

    def __init__(self, api_key: str, store_id: str | None, store_name: str, chunk_size: int, chunk_overlap: int):
        self.client = OpenAI(api_key=api_key)
        self.store_id = self._ensure_store(store_id, store_name)
        self.chunking_strategy = {
            "type": "static",
            "static": {"max_chunk_size_tokens": chunk_size, "chunk_overlap_tokens": chunk_overlap},
        }

    def _ensure_store(self, store_id: str | None, name: str) -> str:
        if store_id:
            self.client.vector_stores.retrieve(store_id)
            return store_id
        for store in self.client.vector_stores.list(limit=100):
            if store.name == name:
                return store.id
        store = self.client.vector_stores.create(name=name)
        log.info("Created vector store %s (%s)", name, store.id)
        return store.id

    def list_remote(self) -> tuple[dict[str, RemoteDoc], list[RemoteDoc]]:
        """Return (article_id -> doc, stale entries). Failed or duplicate files count as stale."""
        remote: dict[str, RemoteDoc] = {}
        stale: list[RemoteDoc] = []
        for f in self.client.vector_stores.files.list(vector_store_id=self.store_id, limit=100):
            attrs = f.attributes or {}
            entry = RemoteDoc(
                file_id=f.id,
                article_id=str(attrs.get("article_id", "")),
                content_hash=str(attrs.get("content_hash", "")),
            )
            if f.status in ("failed", "cancelled") or not entry.article_id or entry.article_id in remote:
                stale.append(entry)
            else:
                remote[entry.article_id] = entry
        return remote, stale

    def upload(self, doc: Doc) -> str:
        uploaded = self.client.files.create(
            file=(doc.filename, doc.markdown.encode("utf-8"), "text/markdown"),
            purpose="assistants",
        )
        self.client.vector_stores.files.create(
            vector_store_id=self.store_id,
            file_id=uploaded.id,
            attributes={
                "article_id": doc.article_id,
                "content_hash": doc.content_hash,
                "url": doc.url,
                "title": doc.title[:512],
                "updated_at": doc.updated_at,
            },
            chunking_strategy=self.chunking_strategy,
        )
        return uploaded.id

    def remove(self, file_id: str) -> None:
        """Detach from the vector store and delete the underlying file."""
        try:
            self.client.vector_stores.files.delete(file_id=file_id, vector_store_id=self.store_id)
        except NotFoundError:
            pass
        try:
            self.client.files.delete(file_id)
        except NotFoundError:
            pass

    def wait_until_processed(self, file_ids: list[str], timeout: int = 900) -> dict[str, str]:
        """Poll until every file reaches a terminal status. Returns file_id -> status."""
        pending = set(file_ids)
        statuses: dict[str, str] = {}
        deadline = time.monotonic() + timeout
        while pending and time.monotonic() < deadline:
            for file_id in list(pending):
                status = self.client.vector_stores.files.retrieve(
                    file_id=file_id, vector_store_id=self.store_id
                ).status
                if status in TERMINAL_STATUSES:
                    statuses[file_id] = status
                    pending.discard(file_id)
            if pending:
                time.sleep(3)
        for file_id in pending:
            statuses[file_id] = "timeout"
        return statuses

    def ask(self, question: str, system_prompt: str, model: str) -> str:
        response = self.client.responses.create(
            model=model,
            instructions=system_prompt,
            input=question,
            tools=[{"type": "file_search", "vector_store_ids": [self.store_id], "max_num_results": 8}],
        )
        return response.output_text
