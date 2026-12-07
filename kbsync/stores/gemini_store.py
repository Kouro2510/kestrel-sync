"""Gemini File Search store backend.

Same contract as the OpenAI backend: each document carries `article_id` and
`content_hash` as custom metadata, so the store itself is the sync state.
"""

from __future__ import annotations

import io
import logging
import time
from typing import Callable, TypeVar

from google import genai
from google.genai import errors, types

from ..converter import Doc
from ..delta import RemoteDoc

log = logging.getLogger(__name__)
T = TypeVar("T")


def _retry(fn: Callable[[], T], attempts: int = 6) -> T:
    """Retry on rate limits and transient server errors with exponential backoff."""
    for attempt in range(attempts):
        try:
            return fn()
        except errors.APIError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == attempts - 1:
                raise
            wait = min(60, 2 ** (attempt + 1))
            log.warning("Gemini API %s, retrying in %ss", exc.code, wait)
            time.sleep(wait)
    raise RuntimeError("unreachable")


def _metadata(doc: types.Document) -> dict[str, str]:
    return {m.key: m.string_value or "" for m in (doc.custom_metadata or []) if m.key}


class GeminiStore:
    provider = "gemini"

    def __init__(self, api_key: str, store_id: str | None, store_name: str, chunk_size: int, chunk_overlap: int):
        # A request timeout (ms) so a stalled upload fails and is retried instead of hanging the job.
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=120_000))
        self.store_id = self._ensure_store(store_id, store_name)
        self.chunking_config = types.ChunkingConfig(
            white_space_config=types.WhiteSpaceConfig(
                max_tokens_per_chunk=chunk_size, max_overlap_tokens=chunk_overlap
            )
        )

    def _ensure_store(self, store_id: str | None, name: str) -> str:
        if store_id:
            return self.client.file_search_stores.get(name=store_id).name
        for store in self.client.file_search_stores.list():
            if store.display_name == name:
                return store.name
        store = self.client.file_search_stores.create(config={"display_name": name})
        log.info("Created File Search store %s (%s)", name, store.name)
        return store.name

    def list_remote(self) -> tuple[dict[str, RemoteDoc], list[RemoteDoc]]:
        remote: dict[str, RemoteDoc] = {}
        stale: list[RemoteDoc] = []
        for doc in self.client.file_search_stores.documents.list(parent=self.store_id, config={"page_size": 20}):
            meta = _metadata(doc)
            entry = RemoteDoc(
                file_id=doc.name,
                article_id=meta.get("article_id", ""),
                content_hash=meta.get("content_hash", ""),
            )
            failed = doc.state == types.DocumentState.STATE_FAILED
            if failed or not entry.article_id or entry.article_id in remote:
                stale.append(entry)
            else:
                remote[entry.article_id] = entry
        return remote, stale

    def upload(self, doc: Doc) -> str:
        """Upload, then wait for the import operation; returns the document name."""
        config = types.UploadToFileSearchStoreConfig(
            display_name=doc.filename,
            mime_type="text/markdown",
            chunking_config=self.chunking_config,
            custom_metadata=[
                types.CustomMetadata(key="article_id", string_value=doc.article_id),
                types.CustomMetadata(key="content_hash", string_value=doc.content_hash),
                types.CustomMetadata(key="url", string_value=doc.url),
                types.CustomMetadata(key="updated_at", string_value=doc.updated_at),
            ],
        )
        operation = _retry(
            lambda: self.client.file_search_stores.upload_to_file_search_store(
                file_search_store_name=self.store_id,
                file=io.BytesIO(doc.markdown.encode("utf-8")),
                config=config,
            )
        )
        deadline = time.monotonic() + 600
        while not operation.done:
            if time.monotonic() > deadline:
                raise TimeoutError(f"Import of {doc.filename} did not finish")
            time.sleep(2)
            operation = _retry(lambda: self.client.operations.get(operation))
        if operation.error:
            raise RuntimeError(f"Import of {doc.filename} failed: {operation.error}")
        return operation.response.document_name

    def remove(self, document_name: str) -> None:
        try:
            _retry(lambda: self.client.file_search_stores.documents.delete(
                name=document_name, config={"force": True}
            ))
        except errors.ClientError as exc:
            if exc.code != 404:
                raise

    def wait_until_processed(self, document_names: list[str], timeout: int = 900) -> dict[str, str]:
        """Return document name -> 'completed' / 'failed' / 'timeout'."""
        pending = set(document_names)
        statuses: dict[str, str] = {}
        deadline = time.monotonic() + timeout
        while pending and time.monotonic() < deadline:
            for name in list(pending):
                state = _retry(lambda: self.client.file_search_stores.documents.get(name=name)).state
                if state == types.DocumentState.STATE_ACTIVE:
                    statuses[name] = "completed"
                elif state == types.DocumentState.STATE_FAILED:
                    statuses[name] = "failed"
                else:
                    continue
                pending.discard(name)
            if pending:
                time.sleep(3)
        for name in pending:
            statuses[name] = "timeout"
        return statuses

    def ask(self, question: str, system_prompt: str, model: str) -> str:
        response = self.client.models.generate_content(
            model=model,
            contents=question,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                tools=[types.Tool(file_search=types.FileSearch(file_search_store_names=[self.store_id]))],
            ),
        )
        return response.text or ""
