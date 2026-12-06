"""Memory: what lets the harness act like the same agent tomorrow.

Two tiers, mirroring how most production agent harnesses split memory:
  - `facts`   : durable key/value store (preferences, standing state) —
                survives indefinitely, small, hand-curated by the agent.
  - `episodes`: an append-only log of what happened (one entry per
                inbox message handled) — bounded by `max_episodes`, used
                for recency-based context ("what did we just discuss").

Backed by a single JSON file so the harness can genuinely restart
(new process, new container) and pick up where it left off — this is
the difference between a long-running agent and a stateless chatbot.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Optional


class Memory:
    def __init__(self, path: str | Path, max_episodes: int = 200):
        self.path = Path(path)
        self.max_episodes = max_episodes
        self._data = {"facts": {}, "episodes": []}
        if self.path.exists():
            try:
                self._data = json.loads(self.path.read_text())
            except (json.JSONDecodeError, OSError):
                pass
        self._data.setdefault("facts", {})
        self._data.setdefault("episodes", [])

    # ---- facts (durable key/value) ----
    def set_fact(self, key: str, value: Any) -> None:
        self._data["facts"][key] = value
        self._save()

    def get_fact(self, key: str, default: Any = None) -> Any:
        return self._data["facts"].get(key, default)

    def all_facts(self) -> dict:
        return dict(self._data["facts"])

    # ---- episodes (append-only recency log) ----
    def log_episode(self, summary: str, meta: Optional[dict] = None) -> None:
        self._data["episodes"].append(
            {"t": time.time(), "summary": summary, "meta": meta or {}}
        )
        if len(self._data["episodes"]) > self.max_episodes:
            # Keep the log bounded: drop oldest half rather than
            # trimming one at a time, so we're not rewriting the file
            # on every single over-the-limit episode.
            keep_from = len(self._data["episodes"]) - self.max_episodes
            self._data["episodes"] = self._data["episodes"][keep_from:]
        self._save()

    def recent_episodes(self, n: int = 10) -> list[dict]:
        return self._data["episodes"][-n:]

    def search_episodes(self, keyword: str, n: int = 5) -> list[dict]:
        keyword = keyword.lower()
        hits = [e for e in self._data["episodes"] if keyword in e["summary"].lower()]
        return hits[-n:]

    # ---- persistence ----
    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._data, indent=2))

    def snapshot(self) -> dict:
        return json.loads(json.dumps(self._data))
