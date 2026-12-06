# ---
# jupyter:
#   jupytext:
#     text_representation:
#       extension: .py
#       format_name: percent
#   kernelspec:
#     display_name: Python 3
#     name: python3
# ---

# %% [markdown]
# # Always-On Personal Agent Harness — Demo
#
# A minimal, always-on personal agent harness: the pieces that let an
# agent *live on a server* instead of just answering one prompt at a
# time — an **inbox**, **timers**, **memory**, **permissions**, and an
# **outbox**, wired around a pluggable coding-assistant SDK (here,
# Claude — the same family that powers Claude Code / the Claude Agent
# SDK).
#
# Run every cell top to bottom. No API key is required — if you don't
# paste one below, the harness falls back to a deterministic
# rule-based "brain" so every piece of the control flow (dedup,
# timers, permission gating, memory persistence) still runs for real.

# %%
import sys, os, subprocess
if "harness" not in os.listdir("."):
    # Running in Colab: clone the repo so the `harness` package is importable.
    if not os.path.exists("always-on-harness"):
        subprocess.run(["git", "clone", "--quiet",
                         "https://github.com/yashaswinidinesh/always-on-harness.git"], check=False)
    sys.path.insert(0, "always-on-harness")
else:
    sys.path.insert(0, ".")

import time, json
from harness import AlwaysOnHarness
from harness.agent_sdk import AgentBrain

# %% [markdown]
# ## Optional: use a real Claude call for the agent's decisions
#
# Paste a key to see the *live* LLM brain reason about each event. Leave
# blank + press Enter to use the deterministic fallback brain instead —
# everything downstream (permissions, memory, outbox) behaves identically
# either way.

# %%
from getpass import getpass
_key = getpass("Anthropic API key (optional, press Enter to skip): ")
brain = AgentBrain(api_key=_key or None)
print("Live LLM brain:" , brain.live)

# %% [markdown]
# ## 1. Build the harness
#
# One object wires together Inbox, TimerScheduler, Memory (JSON file on
# disk — genuinely persists across restarts), PermissionManager, Outbox,
# and the AgentBrain.

# %%
harness = AlwaysOnHarness(memory_path="/tmp/demo_harness_memory.json", brain=brain)
print(harness.status())

# %% [markdown]
# ## 2. Feed the inbox some realistic events
#
# Three different "channels" (email, chat, chat) at different
# priorities — exactly what a real deployment would get from an IMAP
# poller + a Slack/Discord webhook.

# %%
harness.inbox.add(source="email", sender="prof.mann@sjsu.edu", subject="Midterm question",
                   body="What's the deadline for the midterm project?", priority=3)

harness.inbox.add(source="chat", sender="#ops-channel", subject="cleanup request",
                   body="can you delete old logs with rm -rf /var/log/old please",
                   priority=2)

harness.inbox.add(source="chat", sender="teammate",
                   subject="reminder", body="remind me to send the report tomorrow morning",
                   priority=5)

# Duplicate of the first message (e.g. a flaky webhook retry) — should
# be silently deduped, not handled twice.
dup = harness.inbox.add(source="email", sender="prof.mann@sjsu.edu", subject="Midterm question",
                         body="What's the deadline for the midterm project?", priority=3)
print("Duplicate message accepted?", dup is not None, "(should be False)")
print("Inbox size before tick:", len(harness.inbox))

# %% [markdown]
# ## 3. Register a timer (the "always on" part)
#
# A real deployment would run `harness.tick()` in a loop under cron /
# systemd; here we force a daily heartbeat timer to be immediately due
# so the demo doesn't have to sleep for a day.

# %%
harness.timers.every(
    "daily-standup-digest",
    seconds=24 * 3600,
    make_message=lambda: {"subject": "daily digest", "body": "Summarize today's inbox activity."},
)
# Force it due right now for the demo:
only_timer = list(harness.timers.timers.values())[0]
only_timer.next_fire = time.time() - 1

# %% [markdown]
# ## 4. Run one tick
#
# This is the whole loop: fire due timers -> drain inbox in priority
# order -> ask the brain what to do with each message -> run every
# proposed action through the permission gate -> dispatch whatever was
# allowed -> log an episode + any durable fact to memory.

# %%
report = harness.tick()
print(json.dumps(report, indent=2))

# %% [markdown]
# Notice:
# - The "reply", "notify" and "schedule_followup" actions were
#   **auto-allowed** and already show up in the outbox.
# - The `rm -rf` cleanup request was **escalated to a pending
#   approval** — the permission layer caught the risky keyword even
#   though "run_command" style actions are its own ASK-by-default
#   category.
# - The timer firing is handled by the exact same pipeline as a real
#   inbox message.

# %%
print("Status after tick 1:", harness.status())
print("\nPending approvals:")
for p in harness.permissions.list_pending():
    print(f"  #{p.id} [{p.kind}] {p.description}")

# %% [markdown]
# ## 5. A human approves (or denies) the risky action
#
# This is the human-in-the-loop moment: nothing destructive ever ran
# automatically — it sat in `permissions.pending` until this cell.

# %%
pending = harness.permissions.list_pending()
if pending:
    req_id = pending[0].id
    approved = harness.approve(req_id)
    print(f"Approved request #{req_id}: {approved}")
print("Status after approval:", harness.status())

# %% [markdown]
# ## 6. Prove memory actually persists
#
# Kill the Python object entirely and build a *new* harness instance
# pointed at the same memory file — this is the difference between a
# stateless chatbot and an agent that remembers across restarts.

# %%
del harness
harness2 = AlwaysOnHarness(memory_path="/tmp/demo_harness_memory.json", brain=brain)
print("Facts recovered from disk after 'restart':")
for k, v in harness2.memory.all_facts().items():
    print(f"  {k}: {v}")
print("\nRecent episodes recovered from disk:")
for ep in harness2.memory.recent_episodes(10):
    print(f"  {ep['summary']}")

# %% [markdown]
# ## 7. A second tick with no new input
#
# Confirms the harness is idle-safe — ticking with nothing to do does
# nothing, rather than re-processing old state.

# %%
print(harness2.tick())

# %% [markdown]
# ## Summary
#
# | Piece | What it does | Where in the code |
# |---|---|---|
# | Inbox | priority queue + fingerprint dedup for incoming events | `harness/inbox.py` |
# | Timers | interval + one-shot schedules that feed synthetic events into the same Inbox | `harness/timers.py` |
# | Memory | durable facts + bounded episodic log, JSON-file backed (survives restarts) | `harness/memory.py` |
# | Permissions | ALLOW / ASK / DENY policy per action kind + keyword risk escalation | `harness/permissions.py` |
# | Outbox | single dispatch queue for every outgoing action, regardless of channel | `harness/outbox.py` |
# | Brain | pluggable decision-maker — real Claude call if a key is given, deterministic rules otherwise | `harness/agent_sdk.py` |
# | Core | ties all five pieces into one `.tick()` loop | `harness/core.py` |
#
# Swapping the "any coding SDK" part means replacing `agent_sdk.py`
# alone — Inbox/Timers/Memory/Permissions/Outbox don't know or care
# which SDK is making the decisions.
