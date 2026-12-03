"""biolib — USER.md（bio / 用户画像）的唯一写入器。

为什么要有"唯一写入器"：bio 每轮注入系统提示，写坏了整轮对话都受污染。
bio 插件（`~/.hermes/plugins/bio`）、`bioctl.py`、dreaming 三处都要改它，
安全规则只写一遍才不会漂移。

写入的五道闸，按顺序：
  1. 模式闸   `memory/mode.json` 为 readonly / off 时拒写（fail-open：读不到=normal）
  2. 敏感闸   `memory/sensitive.py` 命中 7 类高精度规则时拒写（只拦不脱敏）
  3. 注入闸   `tools.threat_patterns` strict 扫描，因为它会进系统提示
  4. 容量闸   字符数按 MemoryStore 的算法算（`\\n§\\n` 连接去空条目），超限给超出多少
  5. 落盘闸   排他锁 → 备份（留 20 份）→ 原子 replace → 0600 → 校验回读

字符算法必须与 `tools/memory_tool_store.py:ENTRY_DELIMITER.join(entries)` 完全一致，
否则"bioctl 说没超、网关说超了"这种错永远查不出来。
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
# 脚本本身可能装在全局 ~/.hermes/memory（bio 插件硬编码该路径），而 profile 有自己的
# HERMES_HOME。策略文件（mode.json / sensitive.py）只存一份在脚本目录，profile 里有
# 同名文件时优先——这样多 profile 能各自覆盖，又不用复制粘贴。
SCRIPT_DIR = Path(__file__).resolve().parent
MEMORIES = HERMES_HOME / "memories"
BACKUPS = MEMORIES / "backup" / "bio"
CHANGES = MEMORIES / "changes.jsonl"
MEMORY_DIR = HERMES_HOME / "memory"


def policy_file(name: str) -> Path:
    """profile 目录优先，其次脚本目录。只读判断用这个。"""
    local = MEMORY_DIR / name
    if local.exists():
        return local
    fallback = SCRIPT_DIR / name
    return fallback if fallback.exists() else local


MODE_FILE = MEMORY_DIR / "mode.json"
DEFAULT_LIMIT = 1375
KEEP_BACKUPS = 20

ENTRY_DELIMITER = "\n§\n"


# ── 基础路径 ────────────────────────────────────────────────────────────────
def bio_path() -> Path:
    return MEMORIES / "USER.md"


def memory_path() -> Path:
    return MEMORIES / "MEMORY.md"


# ── 模式开关（fail-open）────────────────────────────────────────────────────
def mode() -> str:
    """normal | readonly | off。读不到、格式错、已过期都回 normal。"""
    try:
        data = json.loads(policy_file("mode.json").read_text(encoding="utf-8")) or {}
        value = str(data.get("mode") or "normal").strip().lower()
        if value not in ("normal", "readonly", "off"):
            return "normal"
        until = data.get("until")
        if until and time.time() > float(until):
            return "normal"
        return value
    except Exception:
        return "normal"


def mode_detail() -> dict:
    try:
        data = json.loads(policy_file("mode.json").read_text(encoding="utf-8")) or {}
    except Exception:
        data = {}
    data["_effective"] = mode()
    return data


def set_mode(value: str, minutes: int | None = None) -> dict:
    value = (value or "").strip().lower()
    if value not in ("normal", "readonly", "off"):
        raise ValueError(f"mode 只能是 normal / readonly / off，收到 {value!r}")
    payload: dict = {"mode": value, "set_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    if minutes and value != "normal":
        payload["until"] = time.time() + minutes * 60
        payload["until_human"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(payload["until"]))
    target = policy_file("mode.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    return mode_detail()


# ── 敏感策略 ────────────────────────────────────────────────────────────────
_SENSITIVE_CACHE: dict = {}


def sensitive_refusal(text: str) -> str | None:
    try:
        path = policy_file("sensitive.py")
        if not path.exists():
            return None
        key = str(path)
        if key not in _SENSITIVE_CACHE:
            import importlib.util

            spec = importlib.util.spec_from_file_location("hermes_sensitive", key)
            if not spec or not spec.loader:
                return None
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _SENSITIVE_CACHE[key] = mod
        return _SENSITIVE_CACHE[key].refusal(text)
    except Exception:
        return None


# ── 映射到 MemoryStore 的条目模型 ────────────────────────────────────────────
def entries(text: str) -> list[str]:
    return [e.strip() for e in (text or "").split(ENTRY_DELIMITER) if e.strip()]


def char_count(text: str) -> int:
    return len(ENTRY_DELIMITER.join(entries(text)))


def normalize(text: str) -> str:
    return ENTRY_DELIMITER.join(entries(text))


def limit() -> int:
    """取 config 的 memory.user_char_limit；profile 没写就回落到全局 config，再回默认 1375。"""
    for base in (HERMES_HOME, Path.home() / ".hermes"):
        try:
            raw = (base / "config.yaml").read_text(encoding="utf-8")
            section = re.search(r"^memory:\s*$(.*?)(?=^\S)", raw, re.S | re.M)
            if section:
                hit = re.search(r"^  user_char_limit:\s*(\d+)", section.group(1), re.M)
                if hit:
                    return int(hit.group(1))
        except Exception:
            continue
    return DEFAULT_LIMIT


def usage(text: str | None = None) -> dict:
    current = char_count(read_normalized() if text is None else text)
    cap = limit()
    return {
        "chars": current,
        "limit": cap,
        "remaining": cap - current,
        "pct": min(100, int(current / cap * 100)) if cap else 0,
    }


# ── 读 ──────────────────────────────────────────────────────────────────────
def read_normalized() -> str:
    try:
        return normalize(bio_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ""


# ── 写 ──────────────────────────────────────────────────────────────────────
def _sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _threat(text: str) -> str | None:
    try:
        from tools.threat_patterns import first_threat_message

        return first_threat_message(text, scope="strict")
    except Exception:
        return None


def _backup(current: str) -> Path | None:
    if not current.strip():
        return None
    BACKUPS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = BACKUPS / f"USER-{stamp}.md"
    target.write_text(current, encoding="utf-8")
    os.chmod(target, 0o600)
    old = sorted(BACKUPS.glob("USER-*.md"))
    for path in old[:-KEEP_BACKUPS]:
        try:
            path.unlink()
        except OSError:
            pass
    return target


def _log(entry: dict) -> None:
    try:
        MEMORIES.mkdir(parents=True, exist_ok=True)
        seq = 1
        try:
            with CHANGES.open(encoding="utf-8") as fh:
                for line in fh:
                    if line.strip():
                        seq += 1
        except FileNotFoundError:
            pass
        record = {"seq": seq, "time": time.strftime("%Y-%m-%d %H:%M:%S%z"), **entry}
        with CHANGES.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _locked_write(text: str, reason: str, kind: str = "bio:write") -> dict:
    path = bio_path()
    MEMORIES.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(".md.lock")
    lock_fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        deadline = time.time() + 10
        while True:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > deadline:
                    return {"success": False, "error": "另一进程正在写 bio（锁等待超时），本次未写入"}
                time.sleep(0.05)

        before = path.read_text(encoding="utf-8") if path.exists() else ""
        backup = _backup(before)

        tmp = path.with_suffix(f".md.tmp.{os.getpid()}")
        tmp.write_text(text, encoding="utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)

        after = path.read_text(encoding="utf-8")
        if after != text:
            return {"success": False, "error": "落盘校验失败：回读内容与写入不一致"}

        _log({
            "file": "USER.md",
            "type": kind,
            "reason": reason,
            "before_sha256": _sha(before),
            "after_sha256": _sha(after),
            "backup": str(backup) if backup else None,
            "backed_up": bool(backup),
            "verified": True,
        })
        return {
            "success": True,
            "usage": usage(after),
            "entries": len(entries(after)),
            "backup": str(backup) if backup else None,
        }
    finally:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        finally:
            os.close(lock_fd)


def write(text: str, reason: str = "bio:write") -> dict:
    current_mode = mode()
    if current_mode != "normal":
        return {"success": False, "error": f"记忆处于 {current_mode} 模式，bio 不接受写入。先切回 normal。"}

    body = normalize(text)
    if not body:
        return {"success": False, "error": "拒绝写入空 bio：要清空请显式说明，并至少保留一行"}

    if hit := sensitive_refusal(body):
        return {"success": False, "error": hit}

    if threat := _threat(body):
        return {"success": False, "error": f"bio 会进系统提示，内容触发注入检测：{threat}"}

    cap = limit()
    count = char_count(body)
    if count > cap:
        return {
            "success": False,
            "error": f"超出上限 {count - cap} 字符（{count:,}/{cap:,}）。先合并或删条目再写。",
            "usage": usage(body),
        }

    return _locked_write(body, reason, kind="bio:write")


def edit(old_string: str, new_string: str, reason: str = "bio:edit") -> dict:
    if not old_string:
        return {"success": False, "error": "old_string 不能为空"}
    current = read_normalized()
    hits = current.count(old_string)
    if hits == 0:
        return {"success": False, "error": "old_string 在 bio 中不存在"}
    if hits > 1:
        return {"success": False, "error": f"old_string 出现 {hits} 次，不唯一；请给更长的上下文"}
    result = write(current.replace(old_string, new_string, 1), reason=reason)
    if result.get("success"):
        result["type"] = "edit"
    return result


def restore(backup_path: str, reason: str = "bio:restore") -> dict:
    source = Path(backup_path).expanduser()
    if not source.is_file():
        return {"success": False, "error": f"备份不存在：{source}"}
    return write(source.read_text(encoding="utf-8"), reason=reason)


if __name__ == "__main__":
    print(json.dumps({"path": str(bio_path()), "usage": usage(), "entries": len(entries(read_normalized())), "mode": mode()}, ensure_ascii=False, indent=2))
