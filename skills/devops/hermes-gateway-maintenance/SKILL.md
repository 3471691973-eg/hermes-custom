---
name: hermes-gateway-maintenance
description: Use when patching or extending the live Hermes install.
version: 1.0.0
author: hermes-curator
license: MIT
metadata:
  hermes:
    tags: [gateway, troubleshooting, self-maintenance, pytest]
    related_skills: [hermes-agent, systematic-debugging]
---

# Hermes gateway maintenance

## When to Use

- A message the user says they sent never reached the agent, or arrived as something else.
- You need to patch gateway code in the hermes-agent checkout and get it loaded.
- You need to add an optional Python dependency (or its model/data files) that the running
  gateway or a plugin imports at runtime.
- You are about to restart or reload the gateway that is serving this conversation.

Working on the gateway that hosts the current conversation: triage why an inbound message
vanished, patch gateway code, and get the change loaded without killing the turn reporting it.

## Never restart the gateway from inside it

The `terminal` lifecycle guard refuses any command that stops/restarts/uninstalls the gateway
when it runs inside the gateway process (`tools/terminal_tool_guards.py::scan_gateway_lifecycle`).
Even `hermes gateway restart --help` is refused; it is not a permissions problem, and
`systemd-run --user` wrappers are refused too. Do not reword, detach, or obfuscate around it —
SIGTERM reaches the unit's whole cgroup and kills the resuming shell mid-flight.

Supported routes, in order:

1. Ask the user to send `/restart` in chat. It drains active runs, writes `.restart_notify.json`,
   exits 75 under systemd so the supervisor respawns the process with fresh modules, and notifies
   the requester when it is back (`gateway/slash_commands.py::_handle_restart_command`).
2. Ask the user to run `hermes gateway restart` from a shell outside the gateway.

State the blocker plainly instead of retrying spellings. After the restart, verify: MainPID
changed (`systemctl --user show -p MainPID --value hermes-gateway`), fresh startup lines in
`~/.hermes/logs/gateway.log`, adapter reconnect, and — the actual proof the new code loaded —
the process start time is later than the patched file's mtime:

```bash
ps -o lstart= -p "$(systemctl --user show -p MainPID --value hermes-gateway)"
stat -c '%y' ~/.hermes/hermes-agent/<patched>.py
```

Process started after the mtime = patched modules imported. Started before = the restart did not
take, whatever the unit says.

## A sent message that "never arrived"

1. `grep -n 'inbound message' ~/.hermes/logs/gateway.log | tail` — was it received at all.
2. `grep -n 'intercepted clarify' ~/.hermes/logs/gateway.log` — a pending clarify swallows the
   next inbound text as that prompt's answer (`gateway/run_inbound.py::_hm_clarify_reply`). The
   agent never sees the message, and the log shows interception instead of an inbound turn.
3. Session boundaries must cancel pending clarifies. `clarify_gateway.clear_session` belongs in
   `_clear_conversation_scope` / `_clear_session_boundary_security_state` beside the approval and
   slash-confirm clears; an entry that survives `/new` also keeps the blocked turn alive until the
   clarify timeout (default 3600s).

`scripts/probe_clarify_boundary.py` asserts the whole invariant — cleared, next text routes
normally, other sessions untouched, blocked waiter released — against the repo venv.

## Patch, prove, then hand off the restart

1. Patch the narrowest funnel the code already has (a shared clear/cleanup helper) rather than
   adding a second call site; one comment line carries the WHY.
2. Put the regression test beside the existing tests for that helper, not in a new file.
3. Mutation-check: copy the patched file aside, `git checkout -- <file>`, re-run the test and
   require it to FAIL, then restore the copy. A test that passes on unfixed code proves nothing.
4. Report in five lines: 改动 / 验证 / 风险 / 下一步, with `file:line` for the change.

Pitfalls:

- `patch` matches unique text, and a sentinel comment can sit mid-function: after inserting a
  test, read the file tail to confirm it did not split the function above it.
- The running process serves already-imported modules, so a source fix is inert until restart.
  Say so instead of letting the user believe the bug is gone.
- The repo venv ships without `pip`: install with `~/.hermes/bin/uv pip install --python
  ~/.hermes/hermes-agent/venv/bin/python <pkg>`, dry-run first, and run it from a directory
  outside the checkout. Any package the gateway needs at import time is inert until restart —
  see `references/python-deps-into-managed-venv.md` for mirrors, the `exclude-newer` trap, the
  extras trap, spaCy/Hugging Face model fetches, and the footprint measurement.
- Modules cache import failure (`_load_failed_*` flags, `False` sentinels for lazily built
  encoders). Installing the missing package does not clear them: the live process stays on the
  degraded path until restart, so never report "installed, now working" before the restart.
- Local edits to the hermes-agent checkout are wiped by `hermes update`. Keep the diff in a
  scratch copy, note the patch site in memory, and re-apply after updating.

## Files

- `scripts/probe_clarify_boundary.py` — asserts the clarify/session-boundary invariant end to end.
- `references/python-deps-into-managed-venv.md` — adding an optional Python dependency to the
  managed venv: uv invocation, mirror index, cwd/`exclude-newer` trap, avoiding extras bundles,
  spaCy model and Hugging Face model fetches, library-level import probes, RSS/disk cost, restart
  and replay-after-update.
