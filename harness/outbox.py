"""Outbox: how the harness's decisions reach the outside world.

Mirrors the Inbox: a single queue that every action — regardless of
which channel it eventually goes out on (email reply, chat message,
a committed file, a shell command's result) — passes through, so there
is one place to log, rate-limit, and (in a real deployment) actually
dispatch to each channel's SDK/API.
"""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field


_id_counter = itertools.count(1)


@dataclass
class OutboxItem:
    id: int
    kind: str          # e.g. "reply", "send_email", "run_command", "notify"
    target: str         # e.g. the sender being replied to, a channel name
    content: str
    status: str = "queued"   # queued | sent | blocked
    created_at: float = field(default_factory=time.time)
    meta: dict = field(default_factory=dict)


class Outbox:
    def __init__(self):
        self.items: list[OutboxItem] = []

    def enqueue(self, kind: str, target: str, content: str, meta: dict | None = None) -> OutboxItem:
        item = OutboxItem(id=next(_id_counter), kind=kind, target=target, content=content, meta=meta or {})
        self.items.append(item)
        return item

    def mark_blocked(self, item: OutboxItem, reason: str) -> None:
        item.status = "blocked"
        item.meta["blocked_reason"] = reason

    def dispatch_all(self, sender_fn=None) -> list[OutboxItem]:
        """Send every queued item. `sender_fn(item)` is the real
        delivery hook (post to Slack, send SMTP, etc.); when omitted,
        dispatch is simulated by just marking items sent, which is
        all a demo environment can honestly do."""
        sent = []
        for item in self.items:
            if item.status != "queued":
                continue
            if sender_fn:
                sender_fn(item)
            item.status = "sent"
            sent.append(item)
        return sent

    def history(self) -> list[OutboxItem]:
        return list(self.items)
