# Session Prompt Verification

Prove that the memory a *specific* session injected equals the files on disk, then trace where each entry came from. Every command is read-only: `?mode=ro` SQLite URIs, `stat`, `systemctl is-active`, no writes and no model calls. `$H` = `~/.hermes`.

## 1. Session row → hash

```python
import sqlite3
c = sqlite3.connect(f"file:{H}/state.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
r = c.execute("select id,source,started_at,model,profile_name,system_prompt_hash,"
              " message_count,api_call_count from sessions order by started_at desc limit 3").fetchall()
```

`$H/sessions/sessions.json` is a routing mirror only — its own `_README` says the real session list lives in `state.db`. Pick the session by platform + `session_key`, not by file mtime.

## 2. Hash → snapshot, and make the snapshot self-prove

`sessions.system_prompt` is always NULL by design; the text lives content-addressed in `system_prompts(hash, prompt)` (`hermes_state_sessions.py::update_system_prompt`).

```python
txt = c.execute("select prompt from system_prompts where hash=?", (h,)).fetchone()["prompt"]
import hashlib
assert hashlib.sha256(txt.encode()).hexdigest() == h
```

If that assertion fails, stop and report "无法验证": the snapshot no longer matches the hash the session points at, so any diff downstream is against the wrong text.

## 3. Slice the two blocks and diff line by line

- MEMORY block: the line after `MEMORY (your personal notes) [` header, down to the first blank line.
- USER PROFILE block: the line after `USER PROFILE (who the user is) [`, down to the first blank line or an HTML comment (`<!-- hermes-plugin-sections:start`).

```python
norm = lambda s: [l.rstrip() for l in s.strip().split("\n") if l.strip()]
a, b = norm(block_from_prompt), norm(open(f"{H}/memories/MEMORY.md").read())
print(len(a), len(b), a == b)
for d in difflib.unified_diff(b, a, "disk", "prompt", lineterm="", n=1): print(d)
```

Rules that keep this honest:

- Equality of the normalized lists is the verdict; character counts alone are not.
- The header's own numbers (`[46% — 1,032/2,200 chars]`) are a second, cheap check: `len(block)` must equal the numerator, and the percentage is floored.
- Bytes ≠ characters. A 1,799-byte file of Chinese is 1,032 characters; comparing `wc -c` against the header manufactures a false mismatch. Compare `len(text)`.
- Diff direction is `disk → prompt` so the output reads "what the session has that disk lacks".

## 4. Drift check

```bash
stat -c '%y %n' $H/memories/MEMORY.md $H/memories/USER.md
```

Both mtimes earlier than the session's `started_at` ⇒ the prompt was built after the last memory edit, so nothing drifted inside this session. An mtime *later* than `started_at` means memory changed mid-session; say that later turns carry the newer snapshot (the session's `system_prompt_hash` is rewritten on rebuild) instead of claiming the whole session saw one version.

Same trick if a `backup/snapshot-*` directory exists: compare sha256 of its `MEMORY.md`/`USER.md` with the live files to date the last edit and quote which lines were added.

## 5. Per-entry provenance

```python
for kw in keywords:
    rows = c.execute("select distinct timestamp, length(content) L from messages"
                     " where role='user' and content like ? order by timestamp", (f"%{kw}%",)).fetchall()
```

Read the timestamps and the `L` lengths, not just the hit count:

| Pattern | Meaning | Label |
|---|---|---|
| Every hit in one multi-thousand-char `user` row, single timestamp | pasted archive of another platform's history | 【历史记录】, scope unknown |
| Hits spread over several separate task prompts | repeatedly stated constraint | usable as a standing rule, still quote the prompt |
| Hits only in `assistant`/`tool` rows | the agent's own summary | 【无法验证】 |
| Personal-background entries (school, class number, travel taste) | almost always archive-only | never present as confirmed-this-session |

Then read the archive row's paragraph verbatim before quoting it: an entry that reads "standing authorization boundary" may trace to one sentence scoped to that one task.

## 6. When memory cites a source-code rule, open the source

```bash
grep -rn 'SKILL_PROMPT_DESC_LIMIT\s*=' $H/hermes-agent/agent/skill_utils.py
sed -n '155,200p' $H/hermes-agent/tools/skill_manager_tool.py
```

Find the constant **and** the branch guarding it (`if new_skill and ...`), plus the hard cap next to it (`MAX_DESCRIPTION_LENGTH = 1024`). A memory entry written from an error message will merge all of that into one sentence and drop the precondition. Report "memory says X / source is Y at `file:line`" — parallel, not "basically accurate".

Same for paths: a project skill's detail files live under `references/` (`references/state.md`, `references/decisions.md`, `references/archive/YYYY-MM.md`), so an entry that says `state/decisions/archive` is a navigational dead end; confirm with `find <skill>/ -type f`.

## 7. Environment claims: minimum live measurement

```bash
nproc; free -m | head -2; df -h / | tail -1; grep PRETTY /etc/os-release
hermes --version | head -2; sudo -n true && echo SUDO_NOPASS=yes
systemctl list-unit-files '<prefix>*' --no-legend; systemctl is-active <unit> ...
systemctl --user is-enabled <unit>; systemctl --user is-active <unit>
```

SQLite: `python3 -c "import sqlite3;print(sqlite3.sqlite_version)"` works even when no `sqlite3` CLI is installed; `pragma journal_mode` returns the live mode through the read-only URI and needs no CLI. A configured `wal` with a live `delete` (and no `-wal` file beside the DB) is a real finding — but a causal claim like "hit the WAL-reset bug" needs a log; with only the symptom matching, keep it 【待验证】 and say which part you actually measured.

Service claims: `disabled` + `inactive` proves the current state, not the reason it was stopped. State the state as verified and the motive as unverified.

## 8. Report shape

- Every verdict carries its evidence: SQL, command, or `file:line`, plus the measured value.
- Four labels: 【已验证】【源码证实】【历史记录】【待验证】, then a separate numbered "无法验证" list.
- Corrections section: anything the previous report or the memory file itself got wrong, stated as "said X, actual Y", not softened.
- Disclosure line for every incidental write (scratch snapshot copies included): path and whether it can be deleted.
- Say plainly where the evidence stops — snapshot layer, not the literal bytes the model received.
