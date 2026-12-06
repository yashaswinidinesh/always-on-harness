"""Inbox: how events get INTO the harness.

Real deployments wire real channels in here (an IMAP poller, a Slack
Events API webhook, a GitHub issues webhook, a cron-fed RSS reader...).
For this assignment the channels are simulated so the harness can be
demoed end-to-end without external services, but the queue, priority
ordering, and dedup logic are all real.
"""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field
from typing import Optional


_id_counter = itertools.count(1)


@dataclass(order=True)
class InboxMessage:
    sort_index: tuple = field(init=False, repr=False)
    id: int
    source: str          # e.g. "email", "chat", "webhook", "timer"
    sender: str          # e.g. "alice@example.com", "#general"
    subject: str
    body: str
    priority: int = 5    # lower = more urgent (1 = urgent, 9 = low)
    received_at: float = field(default_factory=time.time)
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        # Priority first, then FIFO by id, so equal-priority messages
        # are processed in arrival order.
        self.sort_index = (self.priority, self.id)

    def __repr__(self):
        return f"<InboxMessage #{self.id} [{self.source}/{self.sender}] p{self.priority}: {self.subject!r}>"


class Inbox:
    """A priority-ordered, dedup'd queue of incoming events."""

    def __init__(self):
        self._heap: list[InboxMessage] = []
        self._seen_fingerprints: set[str] = set()
        self.total_received = 0
        self.total_deduped = 0

    def _fingerprint(self, source: str, sender: str, subject: str, body: str) -> str:
        return f"{source}|{sender}|{subject}|{hash(body) % 10_000_000}"

    def add(
        self,
        source: str,
        sender: str,
        subject: str,
        body: str,
        priority: int = 5,
        meta: Optional[dict] = None,
    ) -> Optional[InboxMessage]:
        """Enqueue a message. Returns None (and drops it) if it's a
        duplicate of something already queued/handled this run — this
        is what keeps a flaky webhook retry or a re-polled email from
        making the agent act twice."""
        fp = self._fingerprint(source, sender, subject, body)
        if fp in self._seen_fingerprints:
            self.total_deduped += 1
            return None
        self._seen_fingerprints.add(fp)
        msg = InboxMessage(
            id=next(_id_counter),
            source=source,
            sender=sender,
            subject=subject,
            body=body,
            priority=priority,
            meta=meta or {},
        )
        import heapq
        heapq.heappush(self._heap, msg)
        self.total_received += 1
        return msg

    def pop_next(self) -> Optional[InboxMessage]:
        import heapq
        if not self._heap:
            return None
        return heapq.heappop(self._heap)

    def drain(self, max_items: Optional[int] = None) -> list[InboxMessage]:
        out = []
        while self._heap and (max_items is None or len(out) < max_items):
            out.append(self.pop_next())
        return out

    def __len__(self):
        return len(self._heap)
