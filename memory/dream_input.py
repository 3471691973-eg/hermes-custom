#!/usr/bin/env python3
"""dream_input — 给夜间 dreaming 会话准备输入。

输出（直接作为 cron 任务注入的上下文）：
  1. 上次整理之后的新对话（user/assistant 原文，按会话分组）
  2. 当前 bio（USER.md，逐条编号）
  3. 当前 saved memories（mem0 库，每行 8 位短 id）
  4. 末尾一条 `--commit` 命令：只有真的落地完才执行，它推进标记
  5. 同目录写 `dream-context.json`：短 id → 完整 uuid 映射（给 queue_ops.py 用）

为什么要 commit 标记而不是"读到最后一条"：整理可能中途放弃，
标记没推进，下一晚同样的材料会再来一遍，不会漏。

库被网关占着（qdrant 本地模式独占锁）时，条目段会明确写"读不到"，
不去猜 —— 猜出来的 id 会让 queue_ops 删错条目。

用法:
  dream_input.py            输出上下文
  dream_input.py --commit   标记这批材料已看过/已落地
  dream_input.py --status   看标记与上次整理时间
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
MEMORY_DIR = HERMES_HOME / "memory"
STATE_FILE = MEMORY_DIR / "dream-state.json"
CONTEXT_FILE = MEMORY_DIR / "dream-context.json"
DB = HERMES_HOME / "state.db"

sys.path.insert(0, str(MEMORY_DIR))
import biolib  # noqa: E402
import memread  # noqa: E402

MAX_MESSAGES = 400
MAX_CHARS = 60000
DELIM = "\n§\n"


def _load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _save_state(data: dict) -> None:
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, STATE_FILE)


def _fmt(ts) -> str:
    """state.db 的 timestamp 是 unix 浮点秒，不是 ISO 字符串 —— 两者比大小的结果会静默全错。"""
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(ts)))
    except (TypeError, ValueError):
        return str(ts)


def _new_messages(since: float) -> list[dict]:
    if not DB.exists():
        return []
    uri = f"file:{DB}?mode=ro"
    db = sqlite3.connect(uri, uri=True, timeout=10)
    try:
        rows = db.execute(
            """
            SELECT session_id, role, content, timestamp
              FROM messages
             WHERE role IN ('user', 'assistant')
               AND content IS NOT NULL AND TRIM(content) <> ''
               AND COALESCE(active, 1) = 1
               AND timestamp > ?
             ORDER BY timestamp ASC
             LIMIT ?
            """,
            (float(since), MAX_MESSAGES),
        ).fetchall()
    except sqlite3.Error as exc:
        print(f"（读对话失败：{exc}）")
        return []
    finally:
        db.close()
    return [{"session_id": r[0], "role": r[1], "content": r[2], "timestamp": r[3]} for r in rows]


def _qdrant_path() -> Path:
    """mem0.json 里配置的真实库路径（cron 的 HERMES_HOME 是 profile 目录，直拼会找不到库）。"""
    try:
        cfg = json.loads((HERMES_HOME / "mem0.json").read_text(encoding="utf-8"))
        p = (cfg.get("oss") or {}).get("vector_store", {}).get("config", {}).get("path")
        if p and Path(p).exists():
            return Path(p)
    except Exception:
        pass
    return HERMES_HOME / "mem0_qdrant"


def _memories() -> tuple[list[dict], str]:
    """读 mem0 库；拿不到锁就明确报错，不编造 id。"""
    path = _qdrant_path()
    if not path.exists():
        return [], "（mem0 库尚未建立）"
    # 首选只读 sqlite：cron 里没有 qdrant_client，也不该抢网关的写锁
    items, warn = memread.read_entries(path)
    if items:
        return items, ""
    try:
        from qdrant_client import QdrantClient

        client = QdrantClient(path=str(path))
        try:
            points, _ = client.scroll(collection_name="mem0", limit=500, with_payload=True)
        finally:
            client.close()
    except Exception as exc:
        return [], (f"{warn}；本晚跳过条目审阅" if warn else f"（库被网关占用或不可读：{type(exc).__name__}；本晚跳过条目审阅）")
    items = []
    for point in points:
        payload = point.payload or {}
        text = payload.get("data") or payload.get("memory") or ""
        if text:
            items.append({"id": str(point.id), "memory": text})
    return items, ""


def build_context() -> str:
    state = _load_state()
    since = float(state.get("last_ts") or 0)
    messages = _new_messages(since)
    bio_entries = biolib.entries(biolib.read_normalized())
    items, warn = _memories()

    mapping = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "since": since,
        "since_human": _fmt(since) if since else None,
        "short": {i["id"][:8]: i["id"] for i in items},
        "items": items,
    }
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    CONTEXT_FILE.write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    out: list[str] = []
    out.append(f"# dreaming 输入（自 {_fmt(since) if since else '最早'} 起）")
    out.append("")
    out.append(f"## 1. 新对话（{len(messages)} 条）")
    if not messages:
        out.append("（这段时间没有新对话）")
    else:
        current, budget = None, MAX_CHARS
        for m in messages:
            if m["session_id"] != current:
                current = m["session_id"]
                out.append(f"\n### 会话 {current}")
            text = (m["content"] or "").strip()
            if len(text) > 2000:
                text = text[:2000] + " …（截断）"
            budget -= len(text)
            if budget < 0:
                out.append("（超出预算，其余消息省略）")
                break
            out.append(f"- [{m['role']} {_fmt(m['timestamp'])}] {text}")

    out.append("")
    out.append(f"## 2. 当前 bio（{len(bio_entries)} 条 / {biolib.usage()['chars']} 字符）")
    for i, entry in enumerate(bio_entries, 1):
        out.append(f"{i:>2}. {entry}")

    out.append("")
    out.append(f"## 3. 当前 saved memories（{len(items)} 条）{warn}")
    for item in items:
        out.append(f"- {item['id'][:8]}  {item['memory']}")

    out.append("")
    out.append("## 4. 排队的记忆改动")
    queue = MEMORY_DIR / "pending-ops.jsonl"
    if queue.exists():
        lines = [ln for ln in queue.read_text(encoding="utf-8").splitlines() if ln.strip()]
        out.append(f"（{len(lines)} 条待网关执行）")
        for ln in lines[:50]:
            out.append(f"- {ln}")
    else:
        out.append("（队列为空）")

    out.append("")
    out.append("## 5. 收尾命令")
    out.append(f"短 id → 完整 uuid 映射：{CONTEXT_FILE}")
    out.append(f"落地完成后执行：python3 {Path(__file__).resolve()} --commit")
    return "\n".join(out)


def commit() -> int:
    state = _load_state()
    since = float(state.get("last_ts") or 0)
    messages = _new_messages(since)
    newest = max((m["timestamp"] for m in messages), default=None)
    state["last_ts"] = newest or since
    state["last_commit_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    state["committed_messages"] = len(messages)
    _save_state(state)
    print(f"✔ 标记推进到 {_fmt(state['last_ts'])}（本批 {len(messages)} 条）")

    # 收尾：把记忆层（bio / 笔记 / 记忆工具链）推进仓库。失败只提示，不回滚标记——
    # 记忆已经落盘，网络问题不该让今晚的整理白做。
    sync = Path(__file__).resolve().parent / "memory_sync.py"
    if sync.exists():
        try:
            done = subprocess.run([sys.executable, str(sync)], capture_output=True, text=True, timeout=180)
            tail = (done.stdout or done.stderr or "").strip().splitlines()
            for line in tail[-3:]:
                print("  sync:", line)
        except Exception as exc:
            print(f"  sync: 跳过（{type(exc).__name__}）")
    return 0


def status() -> int:
    state = _load_state()
    print(json.dumps(state or {"note": "尚未整理过（last_ts 未设置，将从头开始）"}, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="dreaming 输入生成器")
    parser.add_argument("--commit", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    if args.commit:
        return commit()
    if args.status:
        return status()
    print(build_context())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
