# Runtime hardening probes — separate "configured" from "in force"

Used when the audit is broader than memory: security controls, DB behaviour, startup warnings, model math, tool surface. Every item below is a read-only probe plus the interpretation that matters.

## Configuration is layered

- `hermes_cli/config_defaults.py` holds every default; `config.yaml` holds overrides only. An empty or absent section (`security: {}`) still applies the full default set — read the defaults file before saying a control is off, and quote the effective value.
- The gateway reads config through a different loader than the CLI; a key the CLI honours can be absent at runtime. Name the loader you read.

## Security posture

- **Prompt-injection scanner.** `tirith_enabled: true` with no binary and `tirith_fail_open: true` means scans are silently skipped. Probe: `which tirith`, plus `$HERMES_HOME/.tirith-install-failed` for the recorded install error. Report "absent", never "enabled".
- **Approval gate.** Effective mode comes from `security.approvals.mode`, default `smart` (an auxiliary model classifies risk). `cron_mode` / `single_query_mode` / `unattended_mode` default to `deny`; timeout 300 s. Quote the mode, not "approvals on".
- **The install audits itself.** Grep `hermes.security_audit` in `errors.log` — it surfaces live host issues (SSH password auth is the recurring one) that no Hermes setting can fix.
- **Protected instruction files** (AGENTS.md / SOUL.md / project `.hermes` config) require human approval even under yolo. Do not propose relaxing this to reduce prompts.

## Database reality

- `PRAGMA journal_mode` on `state.db`: a `delete` result while config says `wal` means the runtime downgraded because the linked SQLite is on the WAL-reset vulnerability list (see the `hermes_state` warning). Consequence is single-writer throughput, not corruption. Do not "fix" it by editing config.
- FTS inventory: `messages_fts` and `messages_fts_trigram` always exist; `messages_fts_cjk` appears only when the bigram extension loads from `$HERMES_HOME/lib/libfts5_cjk.so`.

## Startup warnings worth reading on every audit

- `Stale systemd unit detected: TimeoutStopSec=…` → a drop-in shortened the drain window; the consequence is SIGKILL mid-write, i.e. truncated turns and memory flushes.
- `unknown config keys ignored` → a provider block carries stale keys; harmless in itself, but proof the config drifted from the running version.
- `Tool skill_manage returned error … Description is N chars` → the automatic skill-creation fork keeps failing the 60-char description budget. The auto-learning loop runs and produces nothing; count it as broken, not merely noisy.
- `Context file … TRUNCATED` → a project instruction file exceeded the injected cap; the full file stays readable, but the model is working from a slice.

## Model math

- Context length comes from `agent/model_metadata.py` (longest-key-first match, so `deepseek-flash` must be listed explicitly or it falls to the shorter `deepseek` catch-all).
- Compression fires at `min(compression.threshold × context, compression.threshold_tokens)`. Compute both numbers, then compare against the largest `input_tokens` ever recorded in `session_model_usage` to state whether it has actually fired.

## Tool surface

- The tool list the model really saw is the JSON row in `system_prompts`; the source tree's toolsets are only potential. Measure schema size there — one `tool_search` entry inlining a connector catalog can be 40% of the whole payload, which is a per-request cost no config toggle reveals.

## Reporting these findings

Rank by blast radius, not novelty: credential exposure and silent-kill risk outrank a slower DB; a control that looks enabled but is absent outranks a control that is honestly off. Give each item the probe command, the observed value, and the sentence a reader can check themselves.
