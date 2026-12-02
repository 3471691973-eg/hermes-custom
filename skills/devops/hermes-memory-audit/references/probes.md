# Read-Only Probes

Every command here is read-only: no writes to Hermes state, no model calls. Replace `$H` with the Hermes home (`$HERMES_HOME`, usually `~/.hermes`).

## 1. Version and install kind

```bash
cd "$H/hermes-agent"
git log -1 --format="%h %ci %s"; git describe --tags; git status --porcelain | head -5
python3 -c "import pathlib,re;print([l for l in pathlib.Path('pyproject.toml').read_text().splitlines() if l.startswith('version')])"
```

`git status --porcelain` matters beyond curiosity: a dirty tree (staged deletions etc.) makes a later `hermes update` refuse.

## 2. Config structure without leaking secrets

Never `cat config.yaml` — it can hold a `base_url` with an embedded key. Dump keys with values redacted by key name:

```python
import yaml, re
SECRET = re.compile(r"(key|token|secret|password|passwd|credential|cookie|auth|dsn)", re.I)
def walk(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            kp = f"{path}.{k}" if path else k
            if isinstance(v, (dict, list)): walk(v, kp)
            else: print(f"{kp} = {'<redacted>' if SECRET.search(k) else repr(v)}")
for line in walk(yaml.safe_load(open(f"{H}/config.yaml"))): pass
```

Pitfall: a naive `token` matcher also redacts numeric knobs like `compression.threshold_tokens` — re-read those specific keys directly when you need the number.

## 3. Session DB inventory

```python
import sqlite3
c = sqlite3.connect(f"file:{H}/state.db?mode=ro", uri=True)
print([r[0] for r in c.execute("select name from sqlite_master where type='table'")])
print(c.execute("select * from schema_version").fetchone())
print(c.execute("select * from state_meta").fetchall())
print(c.execute("select id,source,datetime(started_at,'unixepoch','localtime'),message_count,model from sessions order by started_at").fetchall())
print(c.execute("select count(*), datetime(min(timestamp),'unixepoch','localtime'), datetime(max(timestamp),'unixepoch','localtime') from messages").fetchone())
```

Read the **timestamp range and row counts** before anything else — they decide whether any retrieval claim is testable.

FTS inventory (tokenizer reality, not config):

```python
print(c.execute("select name from sqlite_master where name like 'messages_fts%'").fetchall())
print(c.execute("select count(*) from sqlite_master where name='messages_fts_cjk'").fetchone())
```

CJK bigram support needs a loadable extension built from `native/fts5_cjk/` (gcc) and placed where the code looks (`fts5_cjk_so_path()`), plus the `messages_fts_cjk` table. Absent table + absent lib = CJK queries fall back to trigram (≥3 chars) or a LIKE scan.

## 4. Prompt and tool-schema sizing (no API call)

```python
for h, p in c.execute("select hash,prompt from system_prompts"):
    print(h[:12], "chars=", len(p), p[:60].replace("\n", " "))
```

A row starting `{"version"` is the tools-schema snapshot: parse it to get tool count and the per-tool size ranking — one oversized tool (an inlined connector catalog) is usually the single biggest prefill item.

## 5. Measured token cost

```python
print([d[0] for d in c.execute("select * from session_model_usage limit 1").description])
for r in c.execute("select session_id,model,task,api_call_count,input_tokens,output_tokens,cache_read_tokens,reasoning_tokens from session_model_usage"):
    print(r)
```

Rows with `task='background_review'` / `title_generation` / compression tasks are auxiliary spend and belong in their own line of the report, not folded into the main loop.

## 6. Memory files, caps, permissions

```bash
ls -la "$H/memories"; cat "$H/memories/MEMORY.md" 2>/dev/null; stat -c '%a %U %n' "$H/memories"/* 2>/dev/null
python3 -c "import yaml;c=yaml.safe_load(open('$H/config.yaml'));print(c.get('memory'))"
hermes memory status
```

`hermes memory status` is safe (config read): reports built-in injection, provider, and installed plugin backends.

## 7. Code probes that settle capability questions

```bash
grep -n "_memory_parts" -A 25 agent/system_prompt.py                 # where memory enters the prompt
grep -n "MEMORY_BLOCK_HEADERS\|_system_prompt_snapshot" tools/memory_tool_store.py
grep -n "nudge_interval\|retention_days\|cjk_fts\|write_approval" hermes_cli/config_defaults.py
grep -rn "_turns_since_memory\|_iters_since_skill" agent/*.py         # nudge gating for background review
sed -n '1,25p' tools/session_search_tool.py                          # retrieval shapes + caps
sed -n '1,20p' agent/curator.py                                      # skill-only curator, consolidate default off
```

`tools/session_search_tool.py`'s header states the four shapes and that it makes no LLM calls — quote that instead of describing retrieval from memory.

## 8. Backup / retention reality

```bash
ls "$H/backups"; du -sh "$H/backups" "$H/.curator_backups" 2>/dev/null
grep -n "retention_days\|auto_prune" hermes_cli/config_defaults.py | head
```

Config backups are not memory backups. If the report recommends durability, name `hermes backup` explicitly and say what it covers.
