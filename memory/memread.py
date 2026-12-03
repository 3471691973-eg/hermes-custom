#!/usr/bin/env python3
"""memread — 只读读取 mem0 (qdrant 本地模式) 的条目，不依赖 qdrant_client，也不抢锁。

背景：dreaming / SUMMARY 运行在网关之外的独立进程里，而本机没有装 qdrant_client
的运行时装（依赖散在 uv archive 里），所以 `import qdrant_client` 直接 ModuleNotFoundError，
旧脚本于是把「读不到库」误报成「库被网关占用 / 0 条」。

qdrant 本地模式（`path=` 模式）把每个 collection 落在
`<path>/collection/<name>/storage.sqlite` 的两列表 `points(id, point)`：
  - id    = base64(pickle(uuid 字符串))
  - point = pickle(qdrant PointStruct)，payload 里 `data` 就是条目正文

这里用 sqlite3 的 `mode=ro` 只读连接读取并 unpickle；不需要 qdrant 类，
用一个吸收一切的桩类接住反序列化。全程只读，不会拿写锁。

返回 (items, warn)：items 每项 {id, short, memory, created_at}；读不到时 items=[] 并给 warn。
"""

from __future__ import annotations

import base64
import io
import pickle
import sqlite3
from pathlib import Path


class _Stub:
    """吸收任意被 pickle 的类实例，把状态留在 .state 里。"""

    def __new__(cls, *a, **k):
        return object.__new__(cls)

    def __init__(self, *a, **k):
        pass

    def __setstate__(self, state):
        self.state = state


class _AnyUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        return _Stub


def _dig_payload(obj, depth: int = 0):
    if depth > 8:
        return None
    if isinstance(obj, dict):
        if isinstance(obj.get("data"), str):
            return obj
        for v in obj.values():
            found = _dig_payload(v, depth + 1)
            if found is not None:
                return found
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            found = _dig_payload(v, depth + 1)
            if found is not None:
                return found
    elif isinstance(obj, _Stub):
        found = _dig_payload(getattr(obj, "state", None), depth + 1)
        if found is not None:
            return found
    return None


def _decode_id(raw) -> str:
    if isinstance(raw, str):
        raw = base64.b64decode(raw)
    else:
        raw = bytes(raw)
    try:
        return str(pickle.loads(raw))
    except Exception:
        return ""


def read_entries(qdrant_path: Path) -> tuple[list[dict], str]:
    db = Path(qdrant_path) / "collection" / "mem0" / "storage.sqlite"
    if not db.exists():
        return [], "（mem0 库尚未建立）"
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        try:
            rows = con.execute("select id, point from points").fetchall()
        finally:
            con.close()
    except Exception as exc:
        return [], f"（读 mem0 库失败：{type(exc).__name__}）"

    items: list[dict] = []
    for pid, blob in rows:
        if blob is None:
            continue
        try:
            obj = _AnyUnpickler(io.BytesIO(bytes(blob))).load()
        except Exception:
            continue
        payload = _dig_payload(obj) or {}
        text = payload.get("data") or payload.get("memory") or ""
        if not text:
            continue
        ident = _decode_id(pid) if pid is not None else ""
        items.append({
            "id": ident,
            "short": ident[:8],
            "memory": text,
            "created_at": payload.get("created_at"),
            "updated_at": payload.get("updated_at"),
        })
    items.sort(key=lambda x: (x.get("created_at") or "", x["id"]))
    return items, ""
