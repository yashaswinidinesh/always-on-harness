"""AlwaysOnHarness: wires inbox + timers + memory + permissions + outbox
around an AgentBrain into one run loop.

This is the "always on personal agent" the assignment asks for: call
`.tick()` in a loop (a real deployment would run this under a
systemd timer / cron / long-lived process with a sleep), and each tick:

  1. fires any due timers (synthetic inbox messages)
  2. drains the inbox in priority order
  3. for each message, asks the AgentBrain what to do
  4. runs every proposed action through PermissionManager
  5. ALLOW -> executes into the Outbox immediately
     ASK   -> queued as a pending approval (held until a human decides)
     DENY  -> dropped, logged
  6. saves any durable fact + an episode summary to Memory
"""

from __future__ import annotations

from typing import Optional

from .inbox import Inbox
from .timers import TimerScheduler
from .memory import Memory
from .permissions import PermissionManager, Decision
from .outbox import Outbox
from .agent_sdk import AgentBrain


class AlwaysOnHarness:
    def __init__(
        self,
        memory_path: str = "harness_memory.json",
        brain: Optional[AgentBrain] = None,
        permission_policy: Optional[dict] = None,
    ):
        self.inbox = Inbox()
        self.timers = TimerScheduler()
        self.memory = Memory(memory_path)
        self.permissions = PermissionManager(policy=permission_policy)
        self.outbox = Outbox()
        self.brain = brain or AgentBrain()
        self.tick_count = 0
        self.handled_count = 0

    def tick(self, now: Optional[float] = None) -> dict:
        """Run one full cycle. Returns a small report dict, useful for
        the demo notebook and for tests."""
        self.tick_count += 1
        fired_timers = self.timers.tick(self.inbox, now=now)
        handled = []

        for message in self.inbox.drain():
            context = {
                "facts": self.memory.all_facts(),
                "recent_episodes": self.memory.recent_episodes(5),
            }
            decision = self.brain.decide(message, context)

            action_reports = []
            for action in decision.actions:
                verdict, req_id = self.permissions.request(
                    kind=action["kind"], description=action["description"], payload=action.get("payload", {})
                )
                if verdict == Decision.ALLOW:
                    item = self.outbox.enqueue(
                        kind=action["kind"], target=message.sender, content=decision.reply_text,
                        meta={"source_message_id": message.id, "action": action},
                    )
                    action_reports.append({"action": action["kind"], "verdict": "allow", "outbox_id": item.id})
                elif verdict == Decision.ASK:
                    action_reports.append({"action": action["kind"], "verdict": "ask", "approval_id": req_id})
                else:
                    action_reports.append({"action": action["kind"], "verdict": "deny"})

            if decision.remember:
                self.memory.set_fact(f"note_{message.id}", decision.remember)

            self.memory.log_episode(
                summary=f"[{message.source}] {message.sender}: {message.subject} -> {decision.reply_text[:120]}",
                meta={"message_id": message.id, "actions": action_reports},
            )
            self.handled_count += 1
            handled.append({"message": repr(message), "decision_reply": decision.reply_text, "actions": action_reports})

        dispatched = self.outbox.dispatch_all()

        return {
            "tick": self.tick_count,
            "fired_timers": [t.name for t in fired_timers],
            "handled": handled,
            "dispatched_count": len(dispatched),
            "pending_approvals": [p.__dict__ for p in self.permissions.list_pending()],
        }

    def approve(self, req_id: int) -> bool:
        """Approve a pending action and actually execute it into the outbox."""
        req = self.permissions.approve(req_id)
        if not req:
            return False
        item = self.outbox.enqueue(kind=req.kind, target="approved-by-human", content=req.description, meta={"payload": req.payload})
        self.outbox.dispatch_all()
        self.memory.log_episode(f"[approval] human approved action: {req.description[:120]}")
        return True

    def deny(self, req_id: int) -> bool:
        req = self.permissions.deny(req_id)
        if req:
            self.memory.log_episode(f"[approval] human denied action: {req.description[:120]}")
        return bool(req)

    def status(self) -> dict:
        return {
            "ticks": self.tick_count,
            "messages_handled": self.handled_count,
            "inbox_size": len(self.inbox),
            "pending_approvals": len(self.permissions.list_pending()),
            "outbox_sent": sum(1 for i in self.outbox.items if i.status == "sent"),
            "facts_known": len(self.memory.all_facts()),
            "episodes_logged": len(self.memory.recent_episodes(10_000)),
            "brain_live": self.brain.live,
        }
