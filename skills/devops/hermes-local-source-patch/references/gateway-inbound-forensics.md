# Gateway inbound forensics — "my message never got to you"

Use before touching code. The gateway log almost always names the subsystem that consumed the message; the interesting evidence is usually the *absence* of a normal row plus the *presence* of a substitution row.

## 1. Reconstruct the timeline

```bash
ls -l ~/.hermes/logs/gateway.log
tail -n 200 ~/.hermes/logs/gateway.log
```

Rows that matter:

| Row | Meaning |
|---|---|
| `[<Platform>] inbound from=<id> type=dm media=0` | transport accepted an event; `media=0` means no attachment arrived at all |
| `Flushing text batch ... (N chars)` | the text reached the batching layer, with its length |
| `inbound message: platform=... msg='...'` | **normal path** — this text became a user turn |
| `Gateway intercepted <kind> text response (session=..., id=...)` | the text was routed to a *pending prompt* instead of the agent |
| `Gateway retained pending <kind> after <why>` | the text was refused and the prompt kept waiting |
| `Invalidated run generation for <key> → N (<reason>)` | a `/new`, `/stop`, interrupt or reset bumped the generation |
| `Sending command '/new' response` | the reset itself completed |

Diagnostic pattern: user text has a `Flushing text batch` row but **no** `inbound message` row, and the neighbouring lines contain an `intercepted` row → the text was consumed by gateway state, not lost by the transport and not lost by the model.

Correlate by time first, session key second: `agent:main:<platform>:<chat_type>:<id>` identifies the lane, and a `/new` between two messages is exactly the window where stale state shows up.

## 2. Symptom → cause table

| Symptom | Log signature | Cause family | Where to look |
|---|---|---|---|
| Text never became a turn; agent answered nothing | `intercepted clarify text response` | a pending clarify prompt in the same session | `gateway/run_inbound.py::_hm_clarify_reply`, `tools/clarify_gateway.py` |
| Same, but after `/new` | `intercepted ...` *after* the `session_reset` row | pending prompt survived the boundary | the boundary-clearing funnel (below) |
| Turn hangs after a question | no resolution row; clarify entry alive | waiter blocked up to the clarify timeout | `clarify_gateway.wait_for_response`, timeout from `clarify.timeout` / `agent.clarify_timeout` (default 3600s) |
| Text queued, answered minutes later | `_pending_messages` / busy rows | message arrived while a turn was active | `gateway/platforms/base.py` active-session queue, `gateway/run_busy.py` |
| `/stop` works but a control command does not | command fell into the queue | guard bypass rules for control commands | `gateway/run_busy.py` `_PLAIN_COMMANDS` / `_IDLE_COMMANDS` |
| Nothing at all in the log | no `inbound from` row | transport/credential/allowlist, not the agent | platform adapter, `authz_mixin.py` |

## 3. Clarify request lifecycle (the state that eats messages)

1. The `clarify` tool registers an entry: `clarify_gateway.register(clarify_id, session_key, question, choices)` — **open-ended prompts start in text mode**, so the next message *is* the answer by design.
2. The caller blocks in `wait_for_response(clarify_id, timeout)`, polling in 1s slices; timeout comes from `clarify.timeout`, else `agent.clarify_timeout`, else 3600.
3. Typed text resolves it via `attempt_text_response_for_session` (returns `TEXT_RESOLVED` / `TEXT_REJECTED_*` / `TEXT_NO_PENDING`) — only `TEXT_RESOLVED` produces the `intercepted` log line.
4. Cleanup entry points: `clear_session(session_key)` is called from the turn's `finally` (`gateway/run_turn_runner.py`), the cached-agent eviction path, and `unregister_notify`. Its docstring names the intended boundaries: `/new`, shutdown, cached-agent eviction.

Consequence when a boundary misses it: an interrupted turn's `finally` never runs because the turn is still blocked inside `wait_for_response`, so the entry stays alive up to the full timeout and keeps eating the session's messages.

## 4. Boundary-clearing funnels to extend

- `_clear_conversation_scope(session_key, reason=...)` — THE conversation-boundary funnel (`/new`, `/resume`, suspension replacement, compression reset). Slash handlers call it directly; `/new` is `_handle_reset_command` in `gateway/slash_commands_session.py`.
- `_clear_session_boundary_security_state(session_key)` — called from that funnel; holds a `(module, attr, label)` table of per-session state to wipe. It already carried `tools.slash_confirm.clear` and `tools.approval.clear_session`; the clarify entry (`tools.clarify_gateway.clear_session`) was the missing row.
- `_CONVERSATION_SCOPED_STATE` (`gateway/run.py`) — attribute names of per-session dicts cleared by the funnel; a new conversation-scoped dict belongs here.

Rule: adding new per-session pending state means adding it to this table, or every boundary keeps a stale copy.

## 5. Probe skeleton

```python
import sys
sys.path.insert(0, "/home/ubuntu/.hermes/hermes-agent")
from gateway.config import Platform
from gateway.session import SessionSource, build_session_key
from tools import clarify_gateway as cg

def runner():
    from gateway.run import GatewayRunner
    r = object.__new__(GatewayRunner)          # no gateway boot
    r._pending_approvals, r._update_prompt_pending = {}, {}
    r._pending_skills_reload_notes, r._agent_cache_lock = {}, None
    return r

key = build_session_key(SessionSource(platform=Platform.WEIXIN, user_id="u", chat_id="c1",
                                      chat_type="dm"))
entry = cg.register("probe-1", key, "question?", None)
runner()._clear_conversation_scope(key, reason="session_reset")
assert cg.get_pending_for_session(key, include_choice_prompts=True) is None, "stale entry survived"
assert cg.attempt_text_response_for_session(key, "text") == cg.TEXT_NO_PENDING
assert entry.event.is_set(), "waiter not released"
print("ALL PASS")
```

Run with `venv/bin/python` from the checkout; assert on the *state transition* (`TEXT_NO_PENDING`, `event.is_set()`), not on log strings.
