"""Timers: how the harness stays "always on" instead of purely reactive.

Two kinds of timer:
  - interval timers ("every N seconds, do X") — heartbeats, polling loops,
    daily digest jobs
  - one-shot timers ("at time T, do X") — a reminder, a follow-up nudge

`tick(now)` is the harness's heartbeat: called in a loop (or by a real
scheduler / cron in production), it fires any timer whose time has
come and feeds the resulting synthetic inbox message back into the
Inbox, so timers and real external events are handled by the exact
same downstream pipeline.
"""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field
from typing import Callable, Optional


_timer_id_counter = itertools.count(1)


@dataclass
class Timer:
    id: int
    name: str
    next_fire: float
    interval: Optional[float]   # None => one-shot
    make_message: Callable[[], dict]   # returns kwargs for Inbox.add
    fired_count: int = 0
    enabled: bool = True


class TimerScheduler:
    def __init__(self):
        self.timers: dict[int, Timer] = {}

    def every(self, name: str, seconds: float, make_message: Callable[[], dict], start_in: float = 0.0) -> Timer:
        """Register a recurring timer."""
        t = Timer(
            id=next(_timer_id_counter),
            name=name,
            next_fire=time.time() + start_in,
            interval=seconds,
            make_message=make_message,
        )
        self.timers[t.id] = t
        return t

    def at(self, name: str, when: float, make_message: Callable[[], dict]) -> Timer:
        """Register a one-shot timer for an absolute unix timestamp."""
        t = Timer(
            id=next(_timer_id_counter),
            name=name,
            next_fire=when,
            interval=None,
            make_message=make_message,
        )
        self.timers[t.id] = t
        return t

    def cancel(self, timer_id: int) -> bool:
        return self.timers.pop(timer_id, None) is not None

    def tick(self, inbox, now: Optional[float] = None) -> list:
        """Check all timers; fire any that are due by pushing a
        synthetic message into the inbox. Returns the list of fired
        Timer objects this tick."""
        now = now if now is not None else time.time()
        fired = []
        for t in list(self.timers.values()):
            if not t.enabled or t.next_fire > now:
                continue
            kwargs = t.make_message()
            kwargs.setdefault("source", "timer")
            kwargs.setdefault("sender", t.name)
            kwargs.setdefault("priority", 4)
            meta = kwargs.setdefault("meta", {})
            meta["timer_id"] = t.id
            meta["timer_name"] = t.name
            inbox.add(**kwargs)
            t.fired_count += 1
            fired.append(t)
            if t.interval is not None:
                # Catch up to `now` rather than drifting if a tick was
                # late, but never fire more than once per tick.
                t.next_fire += t.interval
                if t.next_fire <= now:
                    t.next_fire = now + t.interval
            else:
                self.timers.pop(t.id, None)
        return fired
