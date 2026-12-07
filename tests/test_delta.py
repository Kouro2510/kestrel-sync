from kbsync.chunking import estimate_chunks
from kbsync.converter import Doc
from kbsync.delta import RemoteDoc, plan_delta


def doc(article_id, content_hash):
    return Doc(article_id, "t", "u", "", f"s-{article_id}", "md", content_hash)


def test_plan_delta_classifies_every_case():
    local = [doc("1", "same"), doc("2", "new-hash"), doc("3", "x")]
    remote = {
        "1": RemoteDoc("f1", "1", "same"),
        "2": RemoteDoc("f2", "2", "old-hash"),
        "4": RemoteDoc("f4", "4", "gone"),
    }
    plan = plan_delta(local, remote)
    assert [d.article_id for d in plan.skipped] == ["1"]
    assert [(d.article_id, r.file_id) for d, r in plan.to_update] == [("2", "f2")]
    assert [d.article_id for d in plan.to_add] == ["3"]
    assert [r.file_id for r in plan.to_remove] == ["f4"]


def test_first_run_adds_everything():
    plan = plan_delta([doc("1", "a"), doc("2", "b")], {})
    assert len(plan.to_add) == 2 and not plan.to_update and not plan.skipped


def test_estimate_chunks_sliding_window():
    assert estimate_chunks(0, 600, 120) == 0
    assert estimate_chunks(600, 600, 120) == 1
    assert estimate_chunks(601, 600, 120) == 2
    assert estimate_chunks(1560, 600, 120) == 3  # windows start at 0, 480, 960
