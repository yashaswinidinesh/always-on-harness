"""Basic sanity tests for the harness. Run with: python -m pytest tests/
(or just `python tests/test_harness.py` — no pytest dependency required)."""

import sys
import time
import tempfile
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from harness import AlwaysOnHarness
from harness.permissions import Decision


def test_dedup():
    h = AlwaysOnHarness(memory_path=tempfile.mktemp(suffix=".json"))
    m1 = h.inbox.add(source="email", sender="a@x.com", subject="hi", body="hello")
    m2 = h.inbox.add(source="email", sender="a@x.com", subject="hi", body="hello")
    assert m1 is not None
    assert m2 is None
    assert h.inbox.total_deduped == 1


def test_timer_fires_into_inbox():
    h = AlwaysOnHarness(memory_path=tempfile.mktemp(suffix=".json"))
    t = h.timers.every("hb", seconds=9999, make_message=lambda: {"subject": "hb", "body": "beat"})
    t.next_fire = time.time() - 1
    report = h.tick()
    assert "hb" in report["fired_timers"]


def test_permission_gating_blocks_destructive_action():
    h = AlwaysOnHarness(memory_path=tempfile.mktemp(suffix=".json"))
    h.inbox.add(source="chat", sender="ops", subject="x", body="please rm -rf /data now")
    report = h.tick()
    assert len(report["pending_approvals"]) == 1
    assert report["pending_approvals"][0]["kind"] == "run_command"
    assert report["dispatched_count"] == 0


def test_memory_persists_across_instances():
    path = tempfile.mktemp(suffix=".json")
    h1 = AlwaysOnHarness(memory_path=path)
    h1.memory.set_fact("favorite_color", "teal")
    h2 = AlwaysOnHarness(memory_path=path)
    assert h2.memory.get_fact("favorite_color") == "teal"


def test_approve_dispatches_action():
    h = AlwaysOnHarness(memory_path=tempfile.mktemp(suffix=".json"))
    h.inbox.add(source="chat", sender="ops", subject="x", body="please rm -rf /data now")
    report = h.tick()
    req_id = report["pending_approvals"][0]["id"]
    before = h.status()["outbox_sent"]
    assert h.approve(req_id) is True
    after = h.status()["outbox_sent"]
    assert after == before + 1


if __name__ == "__main__":
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS: {t.__name__}")
    print(f"\nAll {len(tests)} tests passed.")
