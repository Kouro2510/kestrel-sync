"""Scrape the help center, convert to Markdown, and sync only the delta to the vector store.

Runs once and exits: 0 on success, 1 if any upload failed.
"""

from __future__ import annotations

import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from kbsync.chunking import count_tokens, estimate_chunks
from kbsync.config import Settings, load_settings
from kbsync.converter import Doc, build_documents
from kbsync.delta import plan_delta
from kbsync.scraper import fetch_articles
from kbsync.stores import make_store

log = logging.getLogger("kbsync")


def write_markdown(docs: list[Doc], out_dir: Path) -> None:
    articles_dir = out_dir / "articles"
    articles_dir.mkdir(parents=True, exist_ok=True)
    keep = {doc.filename for doc in docs}
    for old in articles_dir.glob("*.md"):
        if old.name not in keep:
            old.unlink()
    for doc in docs:
        (articles_dir / doc.filename).write_text(doc.markdown, encoding="utf-8")


def run(settings: Settings) -> int:
    started = datetime.now(timezone.utc)
    out_dir = Path(settings.out_dir)

    articles = fetch_articles(settings.help_center_url, settings.locale, settings.max_articles)
    docs = build_documents(articles, settings.help_center_url)
    write_markdown(docs, out_dir)
    log.info("Scraped %d articles -> %s", len(docs), out_dir / "articles")

    sync = make_store(settings)
    log.info("Syncing to %s store %s", sync.provider, sync.store_id)

    remote, stale = sync.list_remote()
    plan = plan_delta(docs, remote)
    log.info(
        "Delta: %d new, %d updated, %d unchanged, %d removed from help center, %d stale files",
        len(plan.to_add), len(plan.to_update), len(plan.skipped), len(plan.to_remove), len(stale),
    )

    to_upload = plan.to_add + [doc for doc, _ in plan.to_update]

    def upload(doc: Doc) -> str | None:
        try:
            return sync.upload(doc)
        except Exception as exc:  # one bad file must not abort the whole run
            log.error("Upload failed for %s: %s", doc.filename, exc)
            return None

    with ThreadPoolExecutor(max_workers=settings.upload_workers) as pool:
        uploaded_ids = list(pool.map(upload, to_upload))
    statuses = sync.wait_until_processed([fid for fid in uploaded_ids if fid])
    failed = [doc.filename for doc, fid in zip(to_upload, uploaded_ids) if statuses.get(fid) != "completed"]

    # An old version is deleted only once its replacement is embedded, so a
    # failed update never leaves the article missing from the store.
    replaced = [old.file_id for doc, old in plan.to_update if doc.filename not in failed]
    obsolete = replaced + [r.file_id for r in plan.to_remove + stale]
    with ThreadPoolExecutor(max_workers=settings.upload_workers) as pool:
        list(pool.map(sync.remove, obsolete))

    def chunks(doc: Doc) -> int:
        return estimate_chunks(count_tokens(doc.markdown, settings.provider), settings.chunk_size, settings.chunk_overlap)

    failed_new = {d.filename for d in plan.to_add} & set(failed)
    in_store = [d for d in docs if d.filename not in failed_new]
    embedded = [doc for doc, fid in zip(to_upload, uploaded_ids) if statuses.get(fid) == "completed"]
    summary = {
        "started_at": started.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "provider": sync.provider,
        "store_id": sync.store_id,
        "articles_scraped": len(docs),
        "added": sum(d.filename not in failed for d in plan.to_add),
        "updated": sum(d.filename not in failed for d, _ in plan.to_update),
        "skipped": len(plan.skipped),
        "removed": len(plan.to_remove),
        "failed": failed,
        "files_embedded_this_run": len(embedded),
        "chunks_embedded_this_run": sum(chunks(d) for d in embedded),
        "files_in_store": len(in_store),
        "chunks_in_store_estimate": sum(chunks(d) for d in in_store),
        "chunking": {"size": settings.chunk_size, "overlap": settings.chunk_overlap,
                     "unit": "words" if settings.provider == "gemini" else "tokens"},
    }
    (out_dir / "last_run.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    log.info(
        "added=%d updated=%d skipped=%d removed=%d failed=%d | embedded %d files / %d chunks this run "
        "| store: %d files / ~%d chunks",
        summary["added"], summary["updated"], summary["skipped"], summary["removed"], len(failed),
        summary["files_embedded_this_run"], summary["chunks_embedded_this_run"],
        summary["files_in_store"], summary["chunks_in_store_estimate"],
    )
    if failed:
        log.error("Failed to embed: %s", ", ".join(failed))
        return 1
    return 0


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    for noisy in ("httpx", "httpx2", "google_genai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    try:
        return run(load_settings())
    except Exception:
        log.exception("Sync failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())
