# mem0 OSS — operating notes

What the installed provider actually does, as opposed to what its config implies. Read before tuning recall, adding provenance fields, or promising the user that something was forgotten.

## The recall floor is not the library default

mem0's `threshold` defaults to `0.1`, which is no floor at all: an out-of-domain question still returns a full page of the nearest rows. Measured here on a 9-entry store — related queries `0.67–0.79`, unrelated `0.38–0.54`, and every one of five test queries returned the entire store. Pass `threshold` through the backend wrapper and drive it from config (`min_score`), filtering in the backend so every call site is honest. Only after a floor exists does dropping per-turn injection from 10 to ~4 stop losing hits.

## Extraction input must exclude assistant turns

Sending user + assistant content together lets the assistant's own explanations be rewritten as "用户使用…" facts. Prompt instructions catch patterned noise (config values, paths, the assistant's own actions) but not an example the assistant phrases as a factual statement — to the extractor that reads as first-person fact. Isolate the input (user content only) instead of hardening the prompt; skip turns below a minimum length so "ok" / "改吧" never pay for an extraction call.

## Provenance fields are cheap; validity is not

Attach `source` (user / assistant / inferred) and `recorded_at` at write time. `recorded_at` is when it was stored, never when the fact became true — keep that distinction so a later consolidation pass can fill `valid_to` without guessing. mem0 nests caller metadata under the row's `metadata` key; read it there, not at top level.

## Deletion is soft and can come back

mem0 records a deletion in `~/.mem0/history.db` and the text survives. Rows have reappeared minutes after deletion, re-derived on the next extraction pass. Verify a deletion by re-reading the store after a later turn rather than trusting the delete response, and prefer marking `valid_to` over hard deletion when the history matters.

## `~/.mem0/history.db` is global

It is not scoped by `vector_store.path` or by a temporary `HERMES_HOME`: an isolation experiment against a copied vector store still writes extraction history into the production DB. Back it up before probing and treat it as shared state when reporting what an experiment touched.

## Retrieval degrades silently when the sparse model is absent

mem0's Qdrant store builds a fastembed BM25 encoder that fetches its model on first use. When that fetch fails, the encoder logs an error and continues **dense-only** — no exception, just weaker matching, plus a 30–60 s retry stall on every add/search. Grep the log for `Failed to load BM25 encoder`; never report "hybrid search" from configuration alone.

## HuggingFace-hosted binaries and models

When `huggingface.co` is unreachable but `hf-mirror.com` answers, export `HF_ENDPOINT=https://hf-mirror.com` for anything built on hf-hub / fastembed. For a tool whose install script hardcodes the HF bucket URL, download the script first, replace only the bucket root, then run it with its own checksum verification — do not pipe a remote script blindly. GitHub release assets often reach through `api.github.com` / `objects.githubusercontent.com` even when `github.com` itself times out.

## Pair it with an append-only verbatim index

An extraction layer cannot answer "what did we do, and why" without inventing detail. Pair it with a verbatim session index (funes: per-turn hook, local multilingual embeddings, `recall` returning session + turn provenance, no LLM at ingest). Division of labour: extraction = profile (push, few entries per turn), verbatim = evidence (pull, on demand). Two independent stores with no shared config, so running both is safe — and the index is what lets the user audit a fact back to the sentence that produced it.
