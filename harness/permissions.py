"""Permissions: the harness is always on, but it is not always allowed.

A long-running agent that can take real actions (send an email, run a
shell command, push to a repo) needs a gate between "the model decided
to do X" and "X actually happens". This module implements a simple
three-tier policy:

  - ALLOW : action executes immediately, logged
  - ASK   : action is queued as a pending approval; a human must call
            `approve()` or `deny()` before it executes (this is what
            makes "always on" safe instead of "always doing things
            while nobody's looking")
  - DENY  : action is rejected outright, never executes

Policy is matched by action "kind" (e.g. "send_email", "run_command"),
with a default fallback and per-kind overrides, plus a simple
risk heuristic (keyword match) that can escalate an otherwise-allowed
action kind to ASK when the content looks dangerous.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Decision(str, Enum):
    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


_req_id_counter = itertools.count(1)

# Keywords that bump an ALLOW-by-default action up to ASK. A real
# deployment would use something richer (a classifier, a cost
# estimate); a keyword list is enough to demonstrate the escalation
# path honestly.
_RISK_KEYWORDS = ("rm -rf", "drop table", "force push", "delete repo", "--force", "sudo")


@dataclass
class PendingApproval:
    id: int
    kind: str
    description: str
    payload: dict
    status: str = "pending"   # pending | approved | denied


class PermissionManager:
    #: sensible out-of-the-box policy: low-stakes, reversible actions
    #: (replying, notifying, scheduling a follow-up) are auto-allowed;
    #: anything that touches external systems or could be destructive
    #: requires a human in the loop.
    DEFAULT_POLICY = {
        "reply": Decision.ALLOW,
        "notify": Decision.ALLOW,
        "schedule_followup": Decision.ALLOW,
        "send_email": Decision.ASK,
        "run_command": Decision.ASK,
        "post_message": Decision.ASK,
    }

    def __init__(self, default: Decision = Decision.ASK, policy: Optional[dict] = None):
        """policy: dict mapping action kind -> Decision for the common case.
        Starts from DEFAULT_POLICY and lets the caller override/extend it."""
        self.default = default
        self.policy = {**self.DEFAULT_POLICY, **(policy or {})}
        self.pending: dict[int, PendingApproval] = {}
        self.audit_log: list[dict] = []

    def classify(self, kind: str, description: str) -> Decision:
        base = self.policy.get(kind, self.default)
        if base == Decision.ALLOW and any(k in description.lower() for k in _RISK_KEYWORDS):
            return Decision.ASK
        return base

    def request(self, kind: str, description: str, payload: Optional[dict] = None) -> tuple[Decision, Optional[int]]:
        """Evaluate an action. Returns (decision, approval_id_or_None).
        ALLOW/DENY are resolved immediately; ASK returns an id the
        human approves/denies later via approve()/deny()."""
        decision = self.classify(kind, description)
        self.audit_log.append({"kind": kind, "description": description, "decision": decision.value})
        if decision == Decision.ASK:
            req_id = next(_req_id_counter)
            self.pending[req_id] = PendingApproval(req_id, kind, description, payload or {})
            return decision, req_id
        return decision, None

    def approve(self, req_id: int) -> Optional[PendingApproval]:
        req = self.pending.get(req_id)
        if req:
            req.status = "approved"
        return req

    def deny(self, req_id: int) -> Optional[PendingApproval]:
        req = self.pending.get(req_id)
        if req:
            req.status = "denied"
        return req

    def list_pending(self) -> list[PendingApproval]:
        return [r for r in self.pending.values() if r.status == "pending"]
