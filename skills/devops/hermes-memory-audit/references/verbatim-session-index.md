# Verbatim session index (funes) — operating notes

The pull-side layer: every turn stored verbatim, retrieved by semantic search with session + turn provenance, no LLM at ingest. Pair it with an extraction layer (mem0) that holds the profile: extraction = what is true about the user, verbatim = what was said and decided. Two independent stores, no shared config, so running both is safe.

## Install behind an unreachable HuggingFace

The install script is served from an HF bucket. When `huggingface.co` times out but `hf-mirror.com` answers, download the script first, replace only the bucket root, and let it run its own checksum + `--version` verification. Never pipe a remote script straight into a shell. The binary is ~200 MB; the multilingual embedding model adds a few hundred more under `~/.cache/huggingface`, so export `HF_ENDPOINT=https://hf-mirror.com` for every funes invocation that may fetch.

## A CJK corpus needs the multilingual model

Indexing with an English-only embedder on a Chinese corpus returns near-random neighbours. Pass `--multilingual` on the first index, then read `funes status`: the `languages:` line should show the dominant language of the actual corpus (`cmn` for a Chinese install). If it does not, the model choice was wrong and every later hit is suspect.

## Non-interactive installs silently no-op

`funes add <agent>` asks for confirmation before seeding the first index. With no TTY it prints `skipped — nothing was wired up` and exits 0 — a success code over zero work. Pipe `yes y |` or run under a pty, then confirm the plugin directory and MCP entry exist.

## Index conversational text only

The default converter emits every block type it finds — `text`, `thinking`, `tool_use`, `tool_result`. On a 22-session corpus that was 11813 chunks / 36 MB, and recall answered a question about a decision with a `tool_use` blob or a reasoning trace rather than the turn where it was decided.

The integration's `convert.py` builds blocks per role in `blocks_for()`. Restrict it to `role in ("user", "assistant")` and keep only the `text` block; the `tool_use_blocks()` helper becomes dead code and should go with it. Same corpus, rebuilt: 907 chunks / 2.2 MB (−92%), spool 12 MB → 1.2 MB, and hits are speech.

Cost, state it to the user: anything that existed only in a tool result — command output, measured numbers, test scores — is no longer recallable from this layer. Route those questions to the session store (`session_search`) instead. The upstream tool has no type-level delete; `scrub` only redacts secrets, so filtering at ingest is the only lever.

## `funes update` overwrites the integration

The update path refreshes the installed agent integrations, so a patched `convert.py` reverts. Keep a copy outside the plugin directory, re-apply after update, then rebuild — an index already built from the old converter keeps its old chunks until it is rebuilt.

## Rebuild procedure

1. Back up `~/.funes/memory` (it is small; a directory copy is enough).
2. Remove `~/.funes/memory` and `~/.funes/index-coverage.json` — leaving the coverage file makes the rebuild skip sessions it believes are indexed.
3. Re-run the converter against the session DB into the spool.
4. `funes index --harness <harness> --yes`, ideally in the background: local embedding on a shared 4-core host runs ~9 chunks/s.

Do not start this with `pkill -f "<pattern>"`. When the invoking command line itself contains the pattern, pkill matches its own shell and SIGTERMs the whole job: exit `-15`, no output, and none of the backup/delete/rebuild steps run. Look the PID up with `pgrep -af` and kill by number — or skip the kill entirely, since indexing is incremental and safe to re-run.

## Verify in this order

1. `funes status`: chunks, sessions, languages, last-indexed time.
2. Recall one question whose answer you know: every hit should be a `text` block, and the score should be high enough to beat unrelated neighbours.
3. MCP: ask the tool catalog for the recall tool by name (`tool_search`) — presence in `hermes mcp list` only proves the config exists, not that this session received the tool. The gateway must start after the MCP entry was written.
4. Volume: compare chunks against the pre-rebuild count. A number that climbs back means the filter was not applied or an unpatched converter rebuilt the spool.
