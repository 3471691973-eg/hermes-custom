#!/usr/bin/env python3
"""Backfill the `bm25` sparse vectors on mem0's Qdrant points.

Why: mem0 2.2.1 stores a dense vector plus, when fastembed is available, a
named sparse vector `bm25` on every point. Points written before fastembed was
installed have no `bm25` entry, so the sparse half of hybrid search can never
match them. This script encodes the sparse vector from the payload text and
upserts it alongside the existing dense vector. Dense vectors and payloads are
left byte-identical.

Usage (gateway MUST be stopped — the local Qdrant storage takes an exclusive
lock):
    hermes gateway stop
    python3 ~/.hermes/memories/tools/mem0_backfill_bm25.py            # dry run
    python3 ~/.hermes/memories/tools/mem0_backfill_bm25.py --apply    # write
    hermes gateway start

Add --path to point at a copy of the store (testing without touching live data).
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

DEFAULT_PATH = Path.home() / ".hermes" / "mem0_qdrant"
DEFAULT_COLLECTION = "mem0"
VENV_PY = Path.home() / ".hermes" / "hermes-agent" / "venv" / "bin" / "python"


def _reexec_into_venv() -> None:
    """mem0's deps live in Hermes' venv; a bare python3 cannot import them."""
    import os

    try:
        import qdrant_client  # noqa: F401
        import fastembed  # noqa: F401
        return
    except ImportError:
        pass
    if os.environ.get("_MEM0_BACKFILL_REEXEC") or not VENV_PY.exists():
        print("ERROR: qdrant_client/fastembed not importable and no venv python found.")
        raise SystemExit(1)
    os.environ["_MEM0_BACKFILL_REEXEC"] = "1"
    os.execv(str(VENV_PY), [str(VENV_PY), os.path.abspath(__file__), *sys.argv[1:]])


_reexec_into_venv()


def fail(msg: str, code: int = 1) -> None:
    print(f"ERROR: {msg}")
    raise SystemExit(code)


def open_client(path: Path):
    from qdrant_client import QdrantClient

    return QdrantClient(path=str(path))


def load_encoder():
    from fastembed import SparseTextEmbedding

    return SparseTextEmbedding(model_name="Qdrant/bm25")


def collect(client, collection: str):
    """Return (need_backfill, already_done); need holds (point, dense_vector)."""
    need, done = [], []
    offset = None
    while True:
        points, offset = client.scroll(
            collection_name=collection,
            limit=256,
            offset=offset,
            with_vectors=True,
            with_payload=True,
        )
        for p in points:
            vec = p.vector
            if isinstance(vec, dict) and "bm25" in vec:
                done.append(p)
            else:
                dense = vec.get("") if isinstance(vec, dict) else vec
                need.append((p, dense))
        if offset is None:
            break
    return need, done


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="actually write (default: dry run)")
    ap.add_argument("--path", type=Path, default=DEFAULT_PATH, help=f"Qdrant store path (default: {DEFAULT_PATH})")
    ap.add_argument("--collection", default=DEFAULT_COLLECTION, help=f"collection name (default: {DEFAULT_COLLECTION})")
    ap.add_argument("--no-backup", action="store_true", help="skip the pre-write backup (not recommended)")
    ap.add_argument("--batch", type=int, default=64, help="upsert batch size (default: 64)")
    args = ap.parse_args()
    collection = args.collection

    path: Path = args.path.expanduser()
    if not path.exists():
        fail(f"store not found: {path}")

    if not path.is_dir():
        fail(f"not a directory: {path}")

    from qdrant_client.models import PointStruct, SparseVector

    try:
        client = open_client(path)
    except RuntimeError as e:
        fail(
            f"{e}\n\n"
            "The gateway holds the lock. Stop it first:\n"
            "    hermes gateway stop\n"
            "then re-run this script, then:\n"
            "    hermes gateway start"
        )

    try:
        if collection not in {c.name for c in client.get_collections().collections}:
            fail(f"collection '{collection}' not found in {path}")

        info = client.get_collection(collection)
        sparse_cfg = info.config.params.sparse_vectors or {}
        if "bm25" not in sparse_cfg:
            fail(
                "collection has no 'bm25' sparse slot — hybrid search is not supported on it.\n"
                "The slot must exist before backfilling (a fresh collection creates it)."
            )

        need, done = collect(client, collection)
        total = len(need) + len(done)
        print(f"store      : {path}")
        print(f"collection : {collection} ({info.points_count} points)")
        print(f"has bm25   : {len(done)}")
        print(f"missing    : {len(need)}")
        print(f"total      : {total}")

        if not need:
            print("\nNothing to do — every point already has a bm25 vector.")
            return

        if not args.apply:
            print("\nDry run. Sample of points that would be backfilled:")
            for p, _ in need[:5]:
                text = (p.payload or {}).get("text_lemmatized") or (p.payload or {}).get("data") or ""
                print(f"  - {p.id}  {text[:70]!r}")
            print("\nRe-run with --apply to write.")
            return

        if not args.no_backup:
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup = path.with_name(f"{path.name}.bak-{stamp}")
            print(f"\nbacking up -> {backup}")
            shutil.copytree(path, backup)
            print(f"backup done ({sum(f.stat().st_size for f in backup.rglob('*') if f.is_file()) / 1e6:.1f} MB)")

        encoder = load_encoder()
        written = 0
        skipped = 0
        for start in range(0, len(need), args.batch):
            chunk = need[start : start + args.batch]
            texts = []
            for p, _ in chunk:
                payload = p.payload or {}
                texts.append(payload.get("text_lemmatized") or payload.get("data") or "")

            nonempty = [(i, t) for i, t in enumerate(texts) if t.strip()]
            sparse_by_idx = {}
            if nonempty:
                for (i, _), emb in zip(nonempty, encoder.embed([t for _, t in nonempty])):
                    sparse_by_idx[i] = SparseVector(
                        indices=[int(x) for x in emb.indices],
                        values=[float(v) for v in emb.values],
                    )

            batch_points = []
            for i, (p, dense) in enumerate(chunk):
                sparse = sparse_by_idx.get(i)
                if sparse is None:
                    skipped += 1
                    continue
                batch_points.append(
                    PointStruct(
                        id=p.id,
                        vector={"": list(dense), "bm25": sparse},
                        payload=p.payload,
                    )
                )
            if batch_points:
                client.upsert(collection_name=collection, points=batch_points)
                written += len(batch_points)
            print(f"  upserted {written}/{len(need)}", end="\r", flush=True)

        print(f"\n\nwritten: {written} | skipped (no text): {skipped}")

        need2, done2 = collect(client, collection)
        print(f"verify: has bm25 {len(done2)}/{len(done2) + len(need2)}")
        if need2:
            print(f"WARNING: {len(need2)} point(s) still missing bm25")
            sys.exit(2)
        print("OK — every point now carries a bm25 sparse vector.")
        print("Start the gateway again: hermes gateway start")
    finally:
        client.close()


if __name__ == "__main__":
    main()
