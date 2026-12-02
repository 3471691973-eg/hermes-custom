#!/usr/bin/env python3
"""Delete conversation-event memories from the local mem0 qdrant store.

Plan file lists each point id with the exact text and a sha256 prefix; the script
re-reads every point before deleting and aborts on any text mismatch, so a stale
plan can never remove the wrong fact.

    python3 mem0_prune.py                 # dry run: show what would be deleted
    python3 mem0_prune.py --apply         # back up the store, then delete

The qdrant file store is single-process: stop the gateway first
(`hermes gateway stop`), run with --apply, then `hermes gateway start`.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
DEFAULT_DB = HERMES_HOME / "mem0_qdrant"
DEFAULT_PLAN = HERMES_HOME / "memories" / "tools" / "mem0_prune_plan.json"
COLLECTION = "mem0"


def _reexec_in_venv() -> None:
    """qdrant_client lives in the repo venv; re-exec there instead of failing on import."""
    try:
        import qdrant_client  # noqa: F401
        return
    except ImportError:
        pass
    for venv in (HERMES_HOME / "hermes-agent" / "venv", HERMES_HOME / "hermes-agent" / ".venv"):
        py = venv / "bin" / "python"
        if py.exists() and Path(sys.executable) != py:
            os.execv(str(py), [str(py), *sys.argv])


def payload_text(payload: dict) -> str:
    for key in ("data", "memory", "text"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def open_store(path: Path):
    from qdrant_client import QdrantClient

    try:
        return QdrantClient(path=str(path))
    except Exception as exc:  # AlreadyLocked / RuntimeError from qdrant local
        msg = str(exc)
        if "already accessed" in msg or "AlreadyLocked" in msg or "Resource temporarily unavailable" in msg:
            sys.exit(
                "库被网关占用（qdrant 文件锁）。先执行：hermes gateway stop\n"
                "跑完 --apply 后再：hermes gateway start"
            )
        raise


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan", default=str(DEFAULT_PLAN))
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--apply", action="store_true", help="actually delete (default: dry run)")
    ap.add_argument("--force", action="store_true", help="delete even if text no longer matches the plan")
    args = ap.parse_args()

    _reexec_in_venv()

    plan = json.loads(Path(args.plan).read_text())
    targets = {item["id"]: item for item in plan["delete"]}
    db = Path(args.db)
    if not db.exists():
        sys.exit(f"库不存在：{db}")

    client = open_store(db)
    points, _ = client.scroll(collection_name=COLLECTION, limit=10_000, with_payload=True, with_vectors=False)
    live = {str(p.id): payload_text(p.payload or {}) for p in points}
    print(f"库：{db}\n现有条目：{len(live)}  计划删除：{len(targets)}  计划保留：{len(plan['keep_ids'])}")

    missing = [i for i in targets if i not in live]
    mismatched = [
        i for i, item in targets.items()
        if i in live and hashlib.sha256(live[i].encode()).hexdigest()[:16] != item["sha256"]
    ]
    if missing:
        print(f"跳过：{len(missing)} 条计划中的 id 已不在库中")
    if mismatched and not args.force:
        print(f"中止：{len(mismatched)} 条内容与计划不一致（库可能已变动）：")
        for i in mismatched[:5]:
            print(f"  - {i[:8]} 现为：{live[i][:50]}")
        print("确认后加 --force 重跑。")
        return 1

    doomed = [i for i in targets if i in live and (args.force or i not in mismatched)]

    if not args.apply:
        print("\n[dry run] 将删除：")
        for i in doomed:
            print(f"  - {live[i][:60]}")
        print(f"\n[dry run] 保留 {len(live) - len(doomed)} 条。加 --apply 执行，会先自动备份库。")
        return 0

    backup = db.with_name(f"{db.name}.bak-{dt.datetime.now():%Y%m%d-%H%M%S}")
    shutil.copytree(db, backup)
    print(f"已备份：{backup}")

    from qdrant_client.models import PointIdsList

    client.delete(collection_name=COLLECTION, points_selector=PointIdsList(points=doomed))
    client.close()

    verify = open_store(db)
    left, _ = verify.scroll(collection_name=COLLECTION, limit=10_000, with_payload=False, with_vectors=False)
    print(f"删除 {len(doomed)} 条 → 现存 {len(left)} 条（预期 {len(live) - len(doomed)}）")
    if len(left) != len(live) - len(doomed):
        print("⚠ 条数与预期不符，请用备份回滚：", backup)
        return 1
    print("OK — 事件型记忆已清理。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
