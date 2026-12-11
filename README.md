# Always-On Personal Agent Harness

**Yashaswini Dinesh** — CMPE-297, Midterm Project Assignment

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/yashaswinidinesh/always-on-harness/blob/main/HarnessDemo.ipynb)

**Video walkthrough:** [Watch the demo](https://drive.google.com/file/d/1u9_XGQoCPosgTFrSc36An9EMQrm035p9/view?usp=share_link)

A minimal, always-on personal agent harness — the scaffolding that lets
an agent live on a server instead of answering one prompt at a time.
Five pieces, each genuinely implemented (not mocked), wired around any
coding-assistant SDK as the decision-making "brain":

- **Inbox** — priority queue of incoming events (email/chat/webhook-style), with fingerprint-based dedup so retries don't cause double-handling
- **Timers** — interval and one-shot schedules that feed synthetic events into the same inbox pipeline, so a heartbeat and a real message are handled identically
- **Memory** — a durable key/value fact store plus a bounded episodic log, backed by a JSON file so it survives a real process restart
- **Permissions** — ALLOW / ASK / DENY policy per action kind, with keyword-based risk escalation (a "safe" action kind can still get escalated to a human approval if its content looks destructive)
- **Outbox** — a single dispatch queue every outgoing action passes through, regardless of which channel it eventually goes out on
- **Brain** — the pluggable "any coding SDK" slot (`harness/agent_sdk.py`). Uses a real Claude call via the `anthropic` SDK when an API key is present; otherwise falls back to a deterministic rule-based brain so the whole harness still runs end-to-end with zero secrets required

## Why this design

The assignment's reference ([avbiswas/neural-agent](https://github.com/avbiswas/neural-agent)) demonstrates the same five-part shape. This implementation keeps each part as its own small, independently testable module rather than one monolithic loop, so any one piece — especially the brain — can be swapped (Claude Agent SDK, OpenAI Agents SDK, Google ADK, Antigravity, ...) without touching the others.

## Repository layout

```
harness/
  inbox.py        # priority queue + dedup
  timers.py       # interval + one-shot scheduler
  memory.py       # JSON-backed facts + episodic log
  permissions.py  # ALLOW / ASK / DENY gating
  outbox.py       # single outgoing dispatch queue
  agent_sdk.py    # Claude-backed brain + deterministic fallback
  core.py         # AlwaysOnHarness — ties it all into one .tick()
tests/
  test_harness.py # 5 sanity tests (dedup, timers, permission gating,
                  # memory persistence across restarts, approval flow)
HarnessDemo.ipynb     # the notebook used in the video
harness_demo_colab.py # jupytext source for the notebook above
requirements.txt
.env.example
```

## How a tick works

```
tick():
  1. fire any due timers -> push synthetic message into inbox
  2. drain inbox in priority order
  3. for each message: ask AgentBrain.decide(message, memory_context)
  4. for each proposed action: PermissionManager.request(...)
       ALLOW -> enqueue into Outbox immediately
       ASK   -> hold as a pending approval until a human calls approve()/deny()
       DENY  -> dropped, logged to the audit trail
  5. dispatch everything queued in the Outbox
  6. log an episode (+ any durable fact) to Memory
```

A real deployment calls `.tick()` from a loop under cron/systemd/a
long-lived process; the demo calls it directly so it's fully
observable in one run.

## Run it yourself

**Colab (recommended, no setup):** use the badge above, then **Runtime → Run all**. No API key is required — leave the key prompt blank to use the deterministic fallback brain; every other part of the harness (dedup, timers, permission gating, memory persistence across a simulated restart) still runs for real.

**Locally:**
```bash
pip install -r requirements.txt
python tests/test_harness.py
```
or open `HarnessDemo.ipynb` / run `harness_demo_colab.py` with Jupytext.

To use a real Claude-backed brain instead of the fallback, set `ANTHROPIC_API_KEY` (see `.env.example`).

## What the demo shows

1. Three simulated inbox events (an email question, a chat message requesting a destructive cleanup, a chat reminder request) plus a duplicate of the first — the duplicate is silently deduped.
2. A timer forced due, flowing through the exact same pipeline as a real message.
3. One `.tick()`: safe actions (reply, notify, schedule a follow-up) are auto-allowed and dispatched; the `rm -rf`-flavored request is escalated to a pending human approval even though its action kind alone wouldn't have required one.
4. A human approves the pending action — it only then actually dispatches.
5. The harness object is deleted and rebuilt from the same memory file, proving facts and episodes survive a real restart, not just an in-process variable.
6. A second, empty tick proves the harness is idle-safe.

## AI-assistance disclosure

Built with Claude (Anthropic) as a coding assistant: architecture discussion, module implementation, debugging the notebook execution (getpass/non-interactive kernel handling), and this README.
