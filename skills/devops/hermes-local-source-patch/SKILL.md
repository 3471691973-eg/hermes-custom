---
name: hermes-local-source-patch
description: "Use when patching the installed Hermes source tree."
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [hermes, gateway, source-patch, verification, logs, restart]
    related_skills: [hermes-memory-audit, hermes-agent]
---

# Patching the Installed Hermes Source Tree

A behaviour bug shows up in this install (a message swallowed, a state that should have been cleared and wasn't). The job is: prove the cause from logs, prove whether the code is stock or already modified, fix it at the one funnel the codebase nominates, and verify with a probe that is shown to fail before the fix and pass after — then hand back the restart and update consequences instead of acting on them.

## When to Use

- A user message was not received / was silently consumed, or a turn hung, and the cause may be gateway state (see `references/gateway-inbound-forensics.md`).
- The user authorizes a change to `~/.hermes/hermes-agent/**` (the installed checkout), not to config.
- A reported behaviour must be separated into "built-in design" vs "the user's own recent change" — that question is answered by `git diff` against `HEAD`, not by reading config.

Not for: changing Hermes behaviour through config/plugins/skills (use `hermes-agent`), or a read-only audit of the install (use `hermes-memory-audit`).

## Hard Rules

1. **Logs before code.** Reconstruct the event timeline from `~/.hermes/logs/gateway.log` first. A guess about which subsystem ate a message costs a code read and a wrong branch; the log line usually names it outright.
2. **Prove stock vs modified before blaming the user's setup.** `git -C ~/.hermes/hermes-agent diff --stat HEAD -- <path>` empty + `git status --short -- <path>` empty means the file is upstream code, so the cause is upstream behaviour or a genuine gap — say that, and stop implying their config did it. Grep `~/.hermes/config.yaml` for the feature key as the second half of the same check.
3. **Patch the funnel, not the caller.** The tree already funnels per-conversation state clearing and similar boundaries in one place (the docstring of the funnel usually says so). Extending the funnel makes every boundary inherit the fix; a local fix in the one handler that reported the symptom leaves the sibling boundaries broken.
4. **A probe that never failed proves nothing.** Verify on the patched tree, then revert the file with `git checkout -- <path>`, re-run the *same* probe and watch it fail, then restore. Report both outputs.
5. **Restart is a separate authorization.** Python source edits do not affect the running gateway. State the requirement and ask; never restart a service on your own initiative.
6. **Assume `hermes update` erases the patch.** Leave a re-apply trail: a numbered file in `~/.hermes/patches/` (step 6) plus the exact `file` + symbol and the probe script path. Offer upstreaming or a plugin/hook as the durable alternative.
7. **Tag claims**: 【源码证实 `file:symbol`】 / 【实测】 / 【推测】. Cite symbols, not only line numbers — line numbers drift on the next release.

## Procedure

### 1. Timeline from the log

`tail -n 200 ~/.hermes/logs/gateway.log`, then read the whole exchange, not the last line: the tell is often a *missing* line (no `inbound message:` row for text the user says they sent) next to a substitution row (`Gateway intercepted ...`). Signature table and commands: `references/gateway-inbound-forensics.md`.

### 2. Locate the mechanism by symbol

```bash
cd ~/.hermes/hermes-agent && grep -rn '<log substring>' --include=*.py . | head
grep -rn 'def <suspect_symbol>' --include=*.py gateway/ tools/ | head
```

Read the handler and the module docstring around it — Hermes docstrings carry the WHY and often state the intended call site ("must be cleared on /new, shutdown, eviction"), which is what turns "behaves oddly" into "call site is missing".

### 3. Find every call site that should have run

`grep -rn '<clear_fn>(' --include=*.py . | grep -v test`. If the candidate cleanup function has a documented multi-boundary contract but only three of the four boundaries call it, the gap is the missing call, not the function.

### 4. Minimal edit at the shared funnel

Prefer a one-entry addition to an existing table/tuple over new branching. Re-read just before patching (`patch` refuses stale context), keep the comment to the mechanism one-liner, and run `git diff --stat -- <path>` immediately after to confirm the blast radius is what you intend.

### 5. Verify with a dependency-free probe + control run

Run probes with the install's own interpreter so imports resolve:

```bash
cd ~/.hermes/hermes-agent && venv/bin/python /home/ubuntu/.hermes/cache/scratch/<probe>.py
```

Structure the probe as four labelled assertions, each printing `ok`, and end with `ALL PASS`:

1. the buggy state is cancelled/cleared by the boundary call;
2. the user-visible consequence is gone (the next event falls through instead of being consumed);
3. a sibling session/key is untouched (scoping survived);
4. any waiter/thread the state was blocking is released.

Then the control run:

```bash
cp <file> /home/ubuntu/.hermes/cache/scratch/<file>.fixed.py
git checkout -- <file> && venv/bin/python <probe>   # must FAIL on assertion 1
cp /home/ubuntu/.hermes/cache/scratch/<file>.fixed.py <file>
venv/bin/python <probe>                            # must print ALL PASS
git diff --stat -- <file>
```

Build objects the way the repo's tests do (`object.__new__(Runner)` + the few attributes the method touches) instead of booting a gateway; keep probes in the scratch dir, never in `~/.hermes/` data dirs.

### 6. Package the edit as a re-appliable patch

The checkout already carries earlier local patches, so `git diff -- <path>` against `HEAD` mixes them with today's edit and is useless as a hand-back artifact. Snapshot each file *before* editing, then diff against the snapshot:

```bash
mkdir -p /home/ubuntu/.hermes/cache/scratch/pre-<name> && cp <relpath> /home/ubuntu/.hermes/cache/scratch/pre-<name>/   # BEFORE editing
# ... edit, verify ...
diff -u --label a/<relpath> --label b/<relpath> \
     /home/ubuntu/.hermes/cache/scratch/pre-<name>/<basename> <relpath> > \
     ~/.hermes/patches/000N-<topic>.patch
cd ~/.hermes/hermes-agent && git apply --reverse --check ~/.hermes/patches/000N-<topic>.patch
```

`diff` exits 1 on every real difference, so never chain it with `&&` — check the output file instead. `--reverse --check` passing means the patch matches the tree exactly; one that only applies with fuzz will mis-apply on the next update. `apply_patches.sh` sweeps `~/.hermes/patches/*.patch` in filename order and skips patches already in the tree, so dropping in a numbered file is the entire registration step.

**Verify the chain, not just each patch.** `git apply --reverse --check P` proves only that P matches the *current* tree; it says nothing about whether P still applies after its predecessors ran. Patches touching the same file drift apart because every predecessor shifts line numbers inside the next patch's context. Replay the whole chain from a clean tree before reporting success:

```bash
cd ~/.hermes/hermes-agent
cp <relpath> /tmp/now.py                      # every file the patches touch
cp <other-relpath> /tmp/now2.py
git checkout -- <same paths>
bash ~/.hermes/patches/apply_patches.sh
diff -q /tmp/now.py <relpath> && diff -q /tmp/now2.py <other-relpath> && echo CHAIN_OK
```

Missing `CHAIN_OK` means a patch was skipped after an earlier one failed — the tree is now missing that change and the next `hermes update` would drop it permanently. Repair by collapsing every patch that touches the same file into ONE suite patch: with the full intended state in the tree, `git diff -- <paths> > ~/.hermes/patches/0002-<topic>-suite.patch`, move the split files to `~/.hermes/patches/archive/`, then replay from pristine and require a byte-identical tree. Granularity is not worth a chain that cannot be replayed.

### 7. Hand over

Five lines: change (`file:symbol`, line count) / verification (control-fail + patched-pass output) / risk (update wipes it; any behavioural edge) / next step (restart needed — ask) / re-apply trail path. In Chinese.

## Pitfalls

- **Scripted batch replacement is silent on a miss.** `str.replace` returns a new object, so an `if text is original_obj` guard silently stops matching after the first replacement and the remaining edits never land. Use `patch` for one or two edits; for a batch, assert each anchor with `.count(old) == 1` before writing, then grep one anchor per change and `py_compile` the file — the loop's own success message proves nothing.
- **Verify stateful backends on a copy, not the live store.** qdrant's local file mode takes an exclusive folder lock held by the running gateway, so a probe opening the real data dir fails on the lock (or serves the already-open instance) and reports a false result. `cp -r` the store into scratch and point a temporary `HERMES_HOME` at the copy.
- **Do not install test dependencies to run the repo suite without approval.** `venv/bin/python -m pytest` failing with `No module named pytest` is state, not a licence: write a standalone probe instead, and say the repo test was not run.
- **Global `git status --short` lies at a glance.** A partial install leaves dozens of staged deletions; scope every status/diff to the path you care about, and never conclude "the file is modified" from the global list.
- **A `/new`-style reset not clearing a pending prompt is a class, not a one-off.** Whenever you add a new per-session pending map (clarify, confirm, approval), add it to the same boundary-clearing table the existing ones use.
- **"Code fixed" ≠ "gateway fixed".** Without a restart the live process keeps the old bytecode; never let the report read as if the behaviour changed already.
- **Do not mirror upstream line numbers into the report as permanent facts.** Name the function; give the line only as of this install.
- **A partially-applied chain looks like a success.** The re-apply script reports `应用 3 / 跳过 1 / 失败 1` and the tree still holds three of the four edits — nothing announces that one change vanished. After any failed re-apply run, restore each patched file from the pre-run snapshot before doing anything else, then fix the chain; never report "patched" from the script's per-file ✔ lines alone.
- **Leave the user's authorization unspent.** Applying the edit the user asked for is in scope; restarting the service, editing config, or rebuilding deps is a new ask each time.

## Files

- `references/gateway-inbound-forensics.md` — symptom → log-signature → cause table for "the message never arrived", the clarify request state machine, the boundary-clearing funnels, and the probe skeleton.
