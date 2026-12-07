"""Decide what changed between the freshly scraped docs and the vector store."""

from __future__ import annotations

from dataclasses import dataclass, field

from .converter import Doc


@dataclass(frozen=True)
class RemoteDoc:
    file_id: str
    article_id: str
    content_hash: str


@dataclass
class DeltaPlan:
    to_add: list[Doc] = field(default_factory=list)
    to_update: list[tuple[Doc, RemoteDoc]] = field(default_factory=list)
    skipped: list[Doc] = field(default_factory=list)
    to_remove: list[RemoteDoc] = field(default_factory=list)


def plan_delta(local: list[Doc], remote: dict[str, RemoteDoc]) -> DeltaPlan:
    """Compare by content hash, so edits that do not change the Markdown are skipped."""
    plan = DeltaPlan()
    for doc in local:
        existing = remote.get(doc.article_id)
        if existing is None:
            plan.to_add.append(doc)
        elif existing.content_hash != doc.content_hash:
            plan.to_update.append((doc, existing))
        else:
            plan.skipped.append(doc)
    local_ids = {doc.article_id for doc in local}
    plan.to_remove = [r for aid, r in remote.items() if aid not in local_ids]
    return plan
