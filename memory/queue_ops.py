#!/usr/bin/env python3
"""queue_ops — 把梦境整理（dreaming）要做的记忆改动排进队列。

为什么不能直接写 mem0：qdrant 本地模式独占文件锁，网关进程持有它。
cron 的 dreaming 跑在独立进程里，直接开库会报 "already accessed by another instance"。
所以它只往 `memory/pending-ops.jsonl` 追加操作，由网关进程在**下一次会话初始化**时
（mem0 插件的 `_drain_pending_ops`）执行并把结果写进 `pending-ops.receipt.jsonl`。

用法:
  queue_ops.py add "用户…" --why "新事实"
  queue_ops.py update <uuid> "新文本" --why "合并同义条目"
  queue_ops.py delete <uuid> --why "过程型条目"
  queue_ops.py list

退出码：0 成功 / 2 参数错误。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
MEMORY_DIR = HERMES_HOME / "memory"
QUEUE = MEMORY_DIR / "pending-ops.jsonl"
RECEIPT = MEMORY_DIR / "pending-ops.receipt.jsonl"


def _append(op: dict) -> None:
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    record = {**op, "queued_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    with QUEUE.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def cmd_add(text: str, why: str) -> int:
    if not text.strip():
        print("✘ 文本为空")
        return 2
    _append({"op": "add", "text": text.strip(), "why": why})
    print(f"✔ 已排队 add（{len(text)} 字）：{text[:50]}")
    return 0


def cmd_update(memory_id: str, text: str, why: str) -> int:
    if not text.strip():
        print("✘ 文本为空")
        return 2
    _append({"op": "update", "id": memory_id.strip(), "text": text.strip(), "why": why})
    print(f"✔ 已排队 update {memory_id[:8]}")
    return 0


def cmd_delete(memory_id: str, why: str) -> int:
    _append({"op": "delete", "id": memory_id.strip(), "why": why})
    print(f"✔ 已排队 delete {memory_id[:8]}")
    return 0


def cmd_list() -> int:
    if not QUEUE.exists():
        print("（队列为空）")
        return 0
    lines = [ln for ln in QUEUE.read_text(encoding="utf-8").splitlines() if ln.strip()]
    print(f"待执行 {len(lines)} 条 → {QUEUE}")
    for ln in lines:
        try:
            op = json.loads(ln)
        except json.JSONDecodeError:
            print(f"  ! 无法解析：{ln[:60]}")
            continue
        ident = (op.get("id") or "")[:8]
        body = op.get("text") or ""
        print(f"  - {op.get('op'):6} {ident:8} {body[:48]}  ({op.get('why') or ''})")
    if RECEIPT.exists():
        last = RECEIPT.read_text(encoding="utf-8").splitlines()[-5:]
        if last:
            print("\n最近回执：")
            for ln in last:
                print(f"  {ln[:120]}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="把 dreaming 的记忆改动排进队列")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_add = sub.add_parser("add")
    p_add.add_argument("text")
    p_add.add_argument("--why", default="")

    p_upd = sub.add_parser("update")
    p_upd.add_argument("id")
    p_upd.add_argument("text")
    p_upd.add_argument("--why", default="")

    p_del = sub.add_parser("delete")
    p_del.add_argument("id")
    p_del.add_argument("--why", default="")

    sub.add_parser("list")

    args = parser.parse_args()
    if args.cmd == "add":
        return cmd_add(args.text, args.why)
    if args.cmd == "update":
        return cmd_update(args.id, args.text, args.why)
    if args.cmd == "delete":
        return cmd_delete(args.id, args.why)
    return cmd_list()


if __name__ == "__main__":
    raise SystemExit(main())
