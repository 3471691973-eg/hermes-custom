#!/usr/bin/env python3
"""build_summary — 生成用户可读的记忆视图 `memory/SUMMARY.md`。

这是"用户能看清单"那一层的落地件：bio 分段 + saved memories 带 8 位短 id，
短 id 是 qdrant point id 的前 8 位，映射用 `--json` 输出，别凭猜。

为什么只读：qdrant 本地模式独占文件锁，网关进程持有它。这里用只读连接尝试，
拿不到就明确写"库被占用"，绝不编造条目 —— 编出来的 id 会让用户删错东西。

用法:
  build_summary.py            重建 SUMMARY.md 并打印路径
  build_summary.py --json     输出 {short: uuid} 映射给 dreaming / 工具用
  build_summary.py --stdout   直接打印不落盘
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


def _qdrant_path() -> Path:
    """mem0.json 里配置的真实库路径（profile 与全局可能不同），读不到再退回默认。"""
    try:
        cfg = json.loads((HERMES_HOME / "mem0.json").read_text(encoding="utf-8"))
        p = (cfg.get("oss") or {}).get("vector_store", {}).get("config", {}).get("path")
        if p and Path(p).exists():
            return Path(p)
    except Exception:
        pass
    return HERMES_HOME / "mem0_qdrant"


QDRANT = _qdrant_path()
SUMMARY = MEMORY_DIR / "SUMMARY.md"

sys.path.insert(0, str(MEMORY_DIR))
import biolib  # noqa: E402
import memread  # noqa: E402


def collect() -> tuple[list[dict], str]:
    if not QDRANT.exists():
        return [], "mem0 库尚未建立"
    # 首选只读 sqlite：不依赖 qdrant_client（cron 里没有）、不抢写锁
    items, warn = memread.read_entries(QDRANT)
    if items:
        return items, ""
    try:
        from qdrant_client import QdrantClient

        client = QdrantClient(path=str(QDRANT))
        try:
            points, _ = client.scroll(collection_name="mem0", limit=1000, with_payload=True)
        finally:
            client.close()
    except ModuleNotFoundError:
        return [], f"{warn}，且缺 qdrant_client" if warn else "缺 qdrant_client（须用 hermes 运行时 python 跑本脚本）"
    except Exception as exc:
        return [], f"{warn}，qdrant 客户端也读不到（{type(exc).__name__}）" if warn else f"库被网关占用或不可读（{type(exc).__name__}）"

    items = []
    for point in points:
        payload = point.payload or {}
        text = payload.get("data") or payload.get("memory") or ""
        if not text:
            continue
        items.append({
            "id": str(point.id),
            "short": str(point.id)[:8],
            "memory": text,
            "source": payload.get("source"),
            "recorded_at": payload.get("recorded_at"),
        })
    return items, ""


def render(items: list[dict], warn: str) -> str:
    bio_text = biolib.read_normalized()
    bio_entries = biolib.entries(bio_text)
    usage = biolib.usage()
    out = [
        "# 记忆视图",
        "",
        f"生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')} · 模式：`{biolib.mode()}`",
        "",
        f"## bio（{len(bio_entries)} 条 / {usage['chars']:,}·{usage['limit']:,} 字符）",
        "",
    ]
    for i, entry in enumerate(bio_entries, 1):
        out.append(f"{i}. {entry}")
    out.append("")
    header = f"## saved memories（{len(items)} 条）"
    out.append(header + (f" — {warn}" if warn else ""))
    out.append("")
    if not items:
        out.append("（暂无条目）" if not warn else "（本次读不到库，稍后重建；见上）")
    else:
        for item in sorted(items, key=lambda x: x["memory"]):
            tag = f" [{item['source']},{item['recorded_at']}]" if item.get("source") or item.get("recorded_at") else ""
            out.append(f"- `{item['short']}` {item['memory']}{tag}")
    out.append("")
    out.append("> 删条目：对话里说「删 <8位id>」；改内存策略见 `bioctl.py mode`。")
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="重建记忆视图")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--stdout", action="store_true")
    args = parser.parse_args()

    items, warn = collect()

    if args.json:
        print(json.dumps({
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "bio": biolib.entries(biolib.read_normalized()),
            "bio_usage": biolib.usage(),
            "mode": biolib.mode(),
            "warning": warn or None,
            "items": items,
            "short": {i["short"]: i["id"] for i in items},
        }, ensure_ascii=False, indent=2))
        return 0

    text = render(items, warn)
    if args.stdout:
        print(text, end="")
        return 0
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SUMMARY.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, SUMMARY)
    print(f"✔ {SUMMARY}（bio {len(biolib.entries(biolib.read_normalized()))} 条，记忆 {len(items)} 条{('，' + warn) if warn else ''}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
