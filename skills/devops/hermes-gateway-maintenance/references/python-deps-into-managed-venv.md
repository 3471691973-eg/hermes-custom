# Installing Python packages into the Hermes-managed venv

Getting an optional dependency into `~/.hermes/hermes-agent/venv` on this host, proving it
loads through the library's own entry point, and handing off the restart that actually makes the
gateway use it. The host is a small cloud box with an unreliable route to PyPI, GitHub release
assets and Hugging Face, so every step below has a mirror/proxy answer.

## 1. Inventory and dry-run before installing

```bash
V=~/.hermes/hermes-agent/venv
~/.hermes/bin/uv pip list --python $V/bin/python | grep -Ei "^(numpy|pydantic|openai|qdrant-client) "
cd /tmp && ~/.hermes/bin/uv pip install --python $V/bin/python \
  --index-url https://mirrors.aliyun.com/pypi/simple/ --dry-run <pkg>
```

The venv ships **without pip**; `uv` at `~/.hermes/bin/uv` is the installer. Read the dry-run's
`+`/`-` lines every time and refuse a plan that uninstalls or downgrades anything — a stale or
lagging mirror index silently resolves an old release (a mirror once offered a rolling latest
while the real pin was two major versions ahead), and a single `uv pip install` would have
swapped the working package out. If the mirror lacks the version, verify the index really has it
(`curl -s <index>/<pkg>/ | grep -oE '<pkg>-[0-9.]+-py3-none-any\.whl' | sort -uV | tail`) before
concluding the package is unavailable.

## 2. Run the install from a neutral directory

`uv` walks up from the cwd and reads the project `pyproject.toml`; `~/.hermes/hermes-agent`
declares `[tool.uv] exclude-newer = "14 days"`, which quarantines anything uploaded inside that
window and fails with `no versions of <pkg>` even though the index serves it. `cd /tmp` first (or
pass `--exclude-newer` explicitly). The failure message names the cutoff date, not the config
file — do not go hunting for an env var.

## 3. Do not install a whole extras group to get one dependency

Read what an extra actually pulls before installing it:

```bash
curl -s https://pypi.org/pypi/<pkg>/<ver>/json | python3 -c "import json,sys; d=json.load(sys.stdin)['info']; \
print(d.get('provides_extra')); [print(r) for r in d['requires_dist'] if 'extra ==' in r]"
```

`mem0ai[extras]` bundles boto3, elasticsearch, langchain, sentence-transformers and transformers —
the last two drag in torch and cost well over a gigabyte, on a 40GB box with 3.6GB RAM. Install
the specific sub-dependency the code path imports (`fastembed` for BM25 sparse vectors, `spacy`
for lemmatization/entity extraction) instead. A log line suggesting `pip install pkg[extras]` is
the library's convenience advice, not a reason to take the bundle.

## 4. spaCy models come from GitHub, not PyPI

Model wheels (`en_core_web_sm-<spacy-minor>.0-py3-none-any.whl`) live on GitHub releases. Match the
minor version to the installed spacy (`spacy 3.8.x` → model `3.8.0`). The `github.com` HEAD
answers 200 while the asset CDN stalls, so test the download, not the URL status:

```bash
curl -L -m 90 -o /tmp/en_core_web_sm-3.8.0-py3-none-any.whl \
  "https://ghfast.top/https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"
~/.hermes/bin/uv pip install --python $V/bin/python --offline /tmp/en_core_web_sm-3.8.0-py3-none-any.whl
```

`uv` rejects a downloaded wheel whose filename lacks a version (`The wheel filename ... is
invalid: Must have a version`) — rename it to the canonical
`<name>-<version>-py3-none-any.whl` before installing. `spacy download` invokes the same blocked
CDN, so do not use it.

## 5. Hugging Face models: mirror once, then rely on the cache

fastembed fetches `Qdrant/bm25` from Hugging Face; direct access times out, `hf-mirror.com`
answers. Prefix the first load only:

```bash
HF_ENDPOINT=https://hf-mirror.com $V/bin/python -c "
from fastembed import SparseTextEmbedding
m = SparseTextEmbedding(model_name='Qdrant/bm25'); r = list(m.embed(['probe']))[0]
print('ok', len(r.indices))"
```

Once cached, a bare `SparseTextEmbedding(...)` loads in about a second with no network, so do not
push `HF_ENDPOINT` into the gateway's unit file for this — it only needs to exist for the cold
fetch.

## 6. Verify through the library's own loader

`import x` proves nothing about the plugin path. Call the exact functions the plugin calls:

```bash
$V/bin/python -c "
import spacy
from mem0.utils.spacy_models import get_nlp_full, get_nlp_lemma
print('lemma', get_nlp_lemma() is not None, 'full', get_nlp_full() is not None)
print([t.lemma_ for t in spacy.load('en_core_web_sm', disable=['ner','parser'])('The users are running tests')])"
```

For NER assertions iterate `doc.ents` (`e.label_`), not `Doc` itself — iterating a `Doc` yields
`Token`, which has `ent_type_` and no `label_`, and the script dies after the real check passed.

## 7. Measure the footprint before claiming it is cheap

Probe the marginal memory, then add it to the gateway's current RSS:

```bash
$V/bin/python -c "
from mem0.utils.spacy_models import get_nlp_full
from fastembed import SparseTextEmbedding
nlp = get_nlp_full(); m = SparseTextEmbedding('Qdrant/bm25'); list(m.embed(['x']))
print(int(open('/proc/self/status').read().split('VmRSS:')[1].split()[0])//1024, 'MB')"
du -sh $V/lib/python3.12/site-packages/{spacy,fastembed,en_core_web_sm*}
```

Loading spacy's full pipeline plus the BM25 encoder costs roughly 180MB over the bare
interpreter and ~140MB of disk. State the number next to the host's free memory instead of
calling the packages "lightweight".

## 8. The restart is part of the install

Modules that failed to import cache their failure: `mem0/utils/spacy_models.py` sets
`_load_failed_full/_load_failed_lemma = True` on the first failure, and the qdrant store stores a
`False` sentinel for the BM25 encoder at construction time. Installing the package does not clear
either, so the running gateway keeps the degraded path indefinitely. Hand off `/restart` in chat
or `hermes gateway restart` from an outside shell, and check for the success lines
(`spaCy lemma model loaded`, `BM25 encoder loaded (fastembed Qdrant/bm25)`) in `agent.log`.

## 9. Inspection when the store is locked

A file-mode qdrant store is exclusively locked by the gateway; opening it directly raises
`Storage folder ... is already accessed by another instance`. Copy it to `$TMPDIR` and open the
copy read-only to read collection config (dense size, `sparse_vectors`, point count). A collection
that already advertises a `bm25` sparse slot needs no rebuild — only points written after the
encoder existed carry sparse vectors, so older rows still match on the dense path alone.

## 10. Replay after `hermes update`

Hand-installed packages are in no manifest. `hermes update` can rebuild or re-sync the venv and
silently drop them. Record the exact install command (index URL, pins, model wheel URL) beside
the source patches so the next update can replay it, and re-run the §6 verification afterwards.

## Reporting

- Five lines: 改动 / 验证 / 风险 / 下一步, with the version table and the measured RSS/disk.
- On a multi-minute install keep the user oriented with one short progress line at the blocking
  step (mirror timeout, proxy download) instead of a long silent tool loop; the user pings with a
  bare "？" when they cannot tell whether anything is happening.
- Say plainly which step still needs the user (the restart) and what evidence will prove it took.
