"""Always-on personal agent harness.

A minimal, always-on harness that wires together the pieces every
server-resident agent needs: an inbox (things arrive), timers (things
happen on a schedule), memory (the agent remembers), permissions (risky
actions get gated), and an outbox (results go back out) — all driven by
a pluggable coding-assistant SDK (Claude) as the "brain" that decides
what to do with each event.
"""

from .inbox import Inbox, InboxMessage
from .timers import TimerScheduler, Timer
from .memory import Memory
from .permissions import PermissionManager, Decision
from .outbox import Outbox, OutboxItem
from .agent_sdk import AgentBrain
from .core import AlwaysOnHarness

__all__ = [
    "Inbox",
    "InboxMessage",
    "TimerScheduler",
    "Timer",
    "Memory",
    "PermissionManager",
    "Decision",
    "Outbox",
    "OutboxItem",
    "AgentBrain",
    "AlwaysOnHarness",
]
