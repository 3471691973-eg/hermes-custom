---
name: hermes-memory-audit
description: "Audit Hermes memory, session recall and continuity."
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [hermes, memory, session-search, audit, continuity, tokens, sqlite]
    related_skills: [hermes-agent, server-resource-triage]
---

# Hermes Memory & Continuity Audit

Answering "能不能长期记住我 / 上次讨论到哪了 / 某个项目现在什么问题" for a real install, and turning that into a load path that does not burn tokens. The job is: prove what the installed version actually does, measure it, then propose a layout — and stop before writing anything.

## When to Use

- The user wants the agent to become a long-term private assistant: stable preferences, past sessions, project state, standing rules.
- The user asks whether history is searchable, whether memory survives a new session, or how much memory costs in tokens.
- The user asks to redesign memory / add project profiles / reduce context cost.
- The user asks for a **pre-change full audit** of the install ("改造前只读审计", capability inventory across model, tools, channels, security, cost). Same discipline, wider scope: `references/runtime-hardening-probes.md`.
- The user asks to prove that **this session's injected MEMORY / USER PROFILE equals the current files on disk**, to trace where a memory entry came from, or to re-check an earlier memory report. Go straight to §9 + `references/session-prompt-verification.md`; no design section needed.

Not for: saving memories during normal work (just call the `memory` tool), debugging context-window compression for one long task, or diagnosing **why a message never reached the agent** / patching a bug in the installed source tree — that is the `hermes-local-source-patch` skill (gateway log forensics + source patching).

## Hard Rules

1. **Read-only until explicitly approved.** A phase-1 audit writes no files, no config, no services, no migrations, no git. The report goes **in the chat** — writing it to a file is itself a forbidden write. If a helper script or a snapshot copy for diffing is unavoidable, keep it in the scratch area (`$TMPDIR`), never in `~/.hermes/` data dirs, and disclose the path plus whether it can be deleted.
2. **The installed code is the only source of truth.** Establish version first (`pyproject.toml` `version`, `git describe --tags`, `git log -1`), then read that tree's modules and that instance's DB. Never infer capability from the newest docs; they describe a different release than the one installed.
3. **Tag every claim**: 【实测】 / 【代码证据 `file:line`】 / 【官方文档】 / 【推测】. No invented numbers, paths, or test results. A report with a labelled guess beats a report with an unlabelled certainty.
4. **Skip and declare**: any check needing writes, restarts, credential reads, or bulk model calls is skipped and listed in the report with the reason.
5. **Report in the user's language, tables over prose, before/after measurable.** For this user: Chinese, compact tables, measured numbers, an explicit "需要你确认" list, and an honest deviations note at the end.

## Procedure

### 1. Version, install kind, live process

`git log -1` + `git describe --tags` + `pyproject.toml` version in the source tree; `ps` for the gateway process and `config.yaml` for model/provider. Record the session-DB schema version too — it dates the features.

### 2. Built-in memory: files, caps, load point

Check `~/.hermes/memories/` (`MEMORY.md`, `USER.md`), the `memory:` config block (limits, `nudge_interval`, `write_approval`, `provider`), and **where it enters the prompt** (`agent/system_prompt.py::_memory_parts`). Verify file permissions; a `664` memory file inside a `700` dir is protected by the dir only.

### 3. Session store and retrieval — treat as two separate facts

"History is saved" and "history is retrievable" are independent answers. Get counts and the **time range** first: an install can have a perfect FTS5 pipeline over 90 messages from today, which proves nothing about recall. Then read the retrieval tool's shape offline (discovery / scroll / read / browse), its caps, and its exclusion rules. Commands: `references/probes.md`.

### 4. Retrieval quality, including CJK

Check the actual tokenizer situation instead of the config flag: which FTS tables exist in the DB, whether the CJK bigram extension is built, and what the fallback path is (trigram needs ≥3 chars; 2-char CJK terms fall to a LIKE scan). For a Chinese-speaking user this decides whether "内存" is searchable.

### 5. Token accounting — measure from the DB, never estimate

`session_model_usage` carries per-task `api_call_count / input_tokens / output_tokens / cache_read_tokens / reasoning_tokens`, and `system_prompts` stores the assembled prompt plus the tools-schema JSON. That is enough to state real per-session cost and the fixed prefill size without spending a single extra API call. Report the big terms separately: history re-send (cache_read), tool schemas, and auxiliary tasks.

### 6. Automation that spends tokens

Background review, title generation, compression summaries, curator consolidation, and external memory providers each add calls or output. Identify which are on, what gates them, and what they cost **before** recommending any be turned off.

### 7. Project continuity: inventory the built-in mechanisms before inventing a convention

Ask what the install already carries for "one project, one archive" and "resume where we stopped" — and whether each is *reachable from the user's platform*:

- **Goal loop** (`/goal`, `/subgoal`, `hermes_cli/goals.py`): a standing goal persisted in the session DB with parked states (`waiting_on_pid`, `waiting_on_session`, `waiting_until`), gates and a turn budget. This is the built-in answer to "resume an interrupted task"; check whether any goal row exists before recommending it. An unused feature is still a feature, but it is not evidence of working continuity.
- **Project workspaces** (`tools/project_tools.py`, `projects.db`): named workspaces whose toolset is GUI-only and off the core tools — on a messaging platform it simply does not exist. Say that instead of promising "project profiles".
- **Kanban** (`kanban.db`, `kanban_*` tools): tables, events and a dispatcher can exist while the tools are absent from the session's toolset. Enumerate the model's real tool list from the `system_prompts` snapshot, not from the source tree.
- **Todo tool** (`todo_list`): short-horizon only; it is not a project archive.

The portable layer that works on every surface stays the convention: one per-project skill, each keeping its own `state.md` detail file, with three-state labels.

### 8. Design the target architecture

Three tiers, mapped onto mechanisms that already exist: persistent profile (small, always injected) → per-project archive loaded on demand → session search for historical detail. Never propose "inject everything" and never propose a vector DB before the built-in keyword path has been measured. Layout, governance and phase plan: `references/target-architecture.md`.

### 9. Verify what a specific session actually injected

When the task is verification rather than redesign, this is the whole job: session row → `system_prompt_hash` → `system_prompts.prompt` (content-addressed; `sessions.system_prompt` is always NULL) → sha256 must equal the stored hash → split the MEMORY and USER PROFILE blocks out of the snapshot and compare **line by line** against `~/.hermes/memories/*.md` → then check file mtimes against `started_at` for mid-session drift, and trace each entry back to a `messages` row. Exact commands, the block-slicing rules, and the provenance decision table: `references/session-prompt-verification.md`. Report at the snapshot layer and say so — you cannot read back the literal request bytes the model received.

### 10. Stop at the gate

End with: what was verified, what is missing, the file list you would create/edit (**not created**), per-item effect/risk/complexity/priority, and the questions the user must answer. Do not start implementing in the same turn, even when the plan is obvious.

## Pitfalls

- **Do not demo retrieval before checking corpus size.** A fresh install has an empty/near-empty history; searching it is theatre. Report "pipeline present, corpus empty, unverified in practice" instead.
- **Memory writes do not change the running session's prompt.** The memory block is a frozen snapshot for prefix-cache stability; a rule the user states now applies from the *next* session. Say this explicitly, or the user tests it in the same conversation and sees it fail.
- **Skill curator ≠ memory curation.** The curator maintains skills only, and its LLM consolidation pass is off by default; do not cite it as automatic memory tidying.
- **Background review is a real cost line, not free tidying.** It forks an auxiliary-model review on nudge intervals and shows up as its own `task` row; measure it before calling it waste, and measure again after disabling it.
- **The memory security scan is about injection, not secrets.** Nothing in the write path rejects an API key, so the "no credentials in memory" rule has to come from the governance section, not the tool.
- **Config flag ≠ built artifact.** `cjk_fts: true` with no compiled extension and no CJK table means the feature is silently absent; check table/lib presence in the DB and filesystem.
- **Read caps look like amnesia.** Per-message retrieval caps (~2k chars) truncate old tool output and archived results; "it doesn't remember the whole design" is usually the cap, not a bug.
- **Never flatten evidence levels to make a report look complete.** Leave "不支持/未确认" as its own status — a padded report is worse than a short one.
- **Never report a count read through a truncated view.** `git status --porcelain` cut to its first five lines looked like "5 deletions" when the real count was 26. Counts come from `wc -l` on the complete output, and any number already published in a report must be re-derived before the next report repeats it. When a prior audit exists, add a corrections section naming what was wrong and why. The same applies to inventory: count skills with `find ~/.hermes/skills -name SKILL.md | wc -l`, and say which top-level dirs actually contain a SKILL.md — hand-counting a directory listing silently loses one and inflates "20+" over an exact 20.
- **A pasted archive is still a `user` message.** Imported history enters `messages` with `role='user'`, so keyword hits prove nothing about the user's current intent. If every hit for a phrase lands in one several-thousand-character message at a single timestamp, the memory entry's source is that archive → label it 【历史记录】 and note the scope is unknown. Only hits spread across separate task prompts count as repeated standing instructions.
- **Memory entries smooth away source-code scope.** A real constant can be a narrower budget than the entry claims: the 60-char skill description limit applies only to `new_skill` (gated by `if new_skill and ...`) while the hard cap is 1024, and the promised "must end with a period" is not validated at all. When verifying a rule the memory attributes to the code, grep the constant *and* read the branch that uses it; report "memory says X / source is Y" side by side instead of grading it "basically right".
- **`system_prompts` can hold orphan rows.** A row with no session referencing its hash (a much larger one usually) is not this session's prompt; list it as unverifiable rather than assuming it belongs to some older turn.
- **The audit itself writes to the session DB.** Audit turns append messages, can trigger the background review fork, and bump token counters. Disclose that in the compliance note (`background_review` ran N times during the audit) so nobody mistakes it for a verification request you made.
- **Check the defaults file, not just `config.yaml`.** An absent section (`security: {}`) still means every default applies — read `hermes_cli/config_defaults.py` before claiming a control is off, and quote the effective value (e.g. approval mode) rather than the file's silence.
- **A provider can be "configured" with one retrieval signal offline.** Embedding-backed backends load their sparse/dense models lazily; a failed model fetch leaves the pipeline running in a degraded mode that raises nothing and only prints one log line. Check the encoder log before reporting a capability, and before blaming recall quality on the data.
- **Isolation experiments leak into shared state.** Copying the vector store is not enough when the provider keeps a process-global history/audit DB outside the store path; back that file up or the experiment's writes are indistinguishable from production.
- **An MCP server in config is not a tool in the session.** `hermes mcp list` reports `enabled` from config; the model only receives the tool once the gateway has started after that entry was written. Verify by asking the tool catalog for the tool by name, not by re-reading the config.
- **`pkill -f` matches its own command line.** Killing a long-running process by pattern from a shell whose command string contains that pattern SIGTERMs the shell itself: exit `-15`, no output, and every later step of the script never runs. Resolve the PID with `pgrep -af` and kill by number.
- **A verbatim index over every block type buries the conversation.** Indexing thinking traces, tool calls and tool results makes machine output the bulk of the corpus, and recall returns blobs where a sentence was wanted. If the index exists to recall what was said, ingest only user/assistant text and route evidence-only questions to the session store.
- **Provider metadata is nested, and its read API is picky.** mem0 nests caller metadata under the row's `metadata` key, `get_all()` rejects a top-level `user_id` (pass `filters={"user_id": ...}`), and a second `QdrantClient(path=...)` on a store the running backend already holds fails on the exclusive lock — read through the backend, or copy the directory excluding `*.lock`.

## Files

- `references/probes.md` — copy-paste read-only commands: redacted config dump, state.db schema/counts/FTS inventory, prompt-snapshot sizing, memory/limits, token table.
- `references/target-architecture.md` — the three-tier layout (USER.md / MEMORY.md-as-index / per-project skill + references), governance rules, phase plan, verification matrix.
- `references/report-delivery.md` — how to hand the audit over: inline-first on chat platforms, and the verified python-docx recipe (CJK fonts, table styling, read-back check) when the user asks for a document.
- `references/session-prompt-verification.md` — prove one session's injected memory equals disk: hash → snapshot → block diff → drift check → per-entry provenance tracing, and the four-label report shape.
- `references/runtime-hardening-probes.md` — wider-scope probes: tirith fail-open, approval defaults, journal_mode downgrade, startup warnings (stale unit, skill-creation failures), model-context vs compression math, real tool-schema size.
- `references/mem0-provider-ops.md` — how the mem0 OSS provider actually behaves: no default recall floor, extraction-input scope, soft-delete resurrection, the global `history.db`, silent dense-only degradation, and pairing with an append-only session index.
- `references/verbatim-session-index.md` — running the pull-side verbatim layer: install behind a blocked HuggingFace, CJK model choice, text-only ingest and its measured effect, the rebuild sequence, and the verification order.
- Host sizing before adding any memory backend: `server-resource-triage`.
