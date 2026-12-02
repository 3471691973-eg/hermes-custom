"""memtrack — 原生工具写入后自动记账（observer only）。

挂载点：Hermes 受支持的插件钩子 ``post_tool_call``（hermes_cli/plugins.py VALID_HOOKS），
由 model_tools.py::_emit_post_tool_call_hook 在工具**执行完成后**触发，payload 含
``tool_name`` / ``args`` / ``result`` / ``status``。

行为：只对可能改文件的工具（memory / skill_manage / write_file / patch）在成功返回后，
重新计算受保护文件的 SHA-256；与 changes.jsonl 里该文件最近一条记录不同才追加一条元数据
记录（不含正文）。不写记忆内容、不改 Hermes 源码、不引入依赖。

失败隔离：本模块任何异常都被吞掉并写入 memtrack-errors.log —— 绝不影响原本成功的工具调用。
环境变量（仅测试用）：MEMTRACK_LOG / MEMTRACK_WATCH / MEMTRACK_ERRLOG / MEMTRACK_DISABLE=1
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import time
import traceback
from pathlib import Path

HOME = Path.home()
HERMES = HOME / ".hermes"
MEM_DIR = HERMES / "memories"
DEFAULT_LOG = MEM_DIR / "changes.jsonl"
DEFAULT_ERRLOG = MEM_DIR / "tools" / "memtrack-errors.log"
MEMCTL_PATH = MEM_DIR / "tools" / "memctl.py"
DELIM = "\n§\n"

# 只有这些工具可能改动受保护文件；其余工具直接返回，零开销
TRIGGER_TOOLS = {"memory", "skill_manage", "write_file", "patch"}

_memctl_cache = None


def _errlog() -> Path:
    return Path(os.environ.get("MEMTRACK_ERRLOG", str(DEFAULT_ERRLOG))).expanduser()


def _write_error(where: str, exc: BaseException | None = None) -> None:
    """记录自身错误：尽量写文件，再退化为 logging。绝不抛出。"""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} [{where}] {type(exc).__name__ if exc else 'Error'}: {exc}\n"
    if exc is not None:
        line += "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)[-3:])
    try:
        p = _errlog()
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, line.encode("utf-8", "replace"))
        finally:
            os.close(fd)
    except Exception:
        try:
            import logging

            logging.getLogger("plugins.memtrack").warning("memtrack error: %s", line.strip())
        except Exception:
            pass


def _watch_paths() -> list[Path]:
    override = os.environ.get("MEMTRACK_WATCH")
    if override:
        return [Path(p).expanduser() for p in override.split(os.pathsep) if p.strip()]
    paths = [
        MEM_DIR / "MEMORY.md",
        MEM_DIR / "USER.md",
        HERMES / "skills" / "personal" / "private-assistant-ops" / "SKILL.md",
    ]
    projects = HERMES / "skills" / "projects"
    if projects.is_dir():
        for skill in sorted(p for p in projects.iterdir() if p.is_dir()):
            refs = skill / "references"
            paths += [refs / "state.md", refs / "decisions.md"]
            archive = refs / "archive"
            if archive.is_dir():
                paths += sorted(archive.glob("*.md"))
    return paths


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_memctl():
    """复用 memctl 的 append_record / last_records，避免两套日志格式。"""
    global _memctl_cache
    if _memctl_cache is not None:
        return _memctl_cache
    spec = importlib.util.spec_from_file_location("memtrack_memctl", str(MEMCTL_PATH))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load memctl from {MEMCTL_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _memctl_cache = mod
    return mod


def _result_ok(result, status) -> bool:
    """只有真正成功的工具调用才记账。"""
    if status not in (None, "", "ok", "success"):
        return False
    if isinstance(result, dict):
        return result.get("success") is not False and result.get("error") is None
    if isinstance(result, str):
        s = result.strip()
        if s.startswith("{"):
            try:
                d = json.loads(s)
                return isinstance(d, dict) and d.get("success") is not False and d.get("error") is None
            except json.JSONDecodeError:
                return True
        return True
    return True


FRESH_WINDOW_S = 180.0


def _targets(tool_name: str, args) -> set[Path]:
    """按工具参数缩窄候选文件；解析不出来就返回空集合（退化为全量 + 新鲜度过滤）。"""
    args = args if isinstance(args, dict) else {}
    out: set[Path] = set()
    if tool_name == "memory":
        target = str(args.get("target") or "").lower()
        if target == "user":
            out.add(MEM_DIR / "USER.md")
        elif target == "memory":
            out.add(MEM_DIR / "MEMORY.md")
        else:
            out |= {MEM_DIR / "USER.md", MEM_DIR / "MEMORY.md"}
    elif tool_name == "skill_manage":
        name = str(args.get("name") or "").strip()
        if name:
            skills = HERMES / "skills"
            for skill_md in skills.glob(f"**/{name}/SKILL.md"):
                out.add(skill_md)
                refs = skill_md.parent / "references"
                out |= {refs / "state.md", refs / "decisions.md"}
                if (refs / "archive").is_dir():
                    out |= set((refs / "archive").glob("*.md"))
    elif tool_name in ("write_file", "patch"):
        for key in ("path", "file_path"):
            raw = args.get(key)
            if raw:
                try:
                    out.add(Path(str(raw)).expanduser().resolve())
                except OSError:
                    pass
    return out


def _fresh(path: Path) -> bool:
    """只认刚被写过的文件，避免把「从未记录过的旧文件」误记成变更。"""
    try:
        return (time.time() - path.stat().st_mtime) <= FRESH_WINDOW_S
    except OSError:
        return False


def _key_for(path: Path) -> str:
    """与 memctl record 的命名规则一致：memories/ 下的用文件名，其余用绝对路径。"""
    return path.name if path.parent == MEM_DIR else str(path)


def _reconcile(tool_name: str, log: Path, args=None) -> list[str]:
    mod = _load_memctl()
    last = mod.last_records(log)
    written = []
    # 测试用 MEMTRACK_WATCH 覆盖时不做参数级缩窄（夹具不在真实路径下）
    narrowed = set() if os.environ.get("MEMTRACK_WATCH") else {p.resolve() for p in _targets(tool_name, args)}
    for path in _watch_paths():
        try:
            if not path.is_file():
                continue
            if narrowed and path.resolve() not in narrowed:
                continue
            if not _fresh(path):
                continue
            digest = _sha(path)
            key = _key_for(path)
            prev = last.get(key)
            if prev and prev.get("after_sha256") == digest:
                continue
            rec = {
                "time": time.strftime("%Y-%m-%d %H:%M:%S%z"),
                "file": key,
                "type": "modify" if prev else "add",
                "reason": f"auto: {tool_name}",
                "before_sha256": (prev or {}).get("after_sha256"),
                "after_sha256": digest,
                "backup": None,
                "backed_up": False,
                "verified": True,
                "source": "memtrack/post_tool_call",
            }
            mod.append_record(rec, log)
            written.append(f"{path.name}#{rec.get('seq')}")
        except Exception as exc:  # 单个文件失败不影响其它文件，也不影响工具调用
            _write_error(f"reconcile:{path}", exc)
    return written


def on_post_tool_call(*, tool_name: str = "", args=None, result=None, status=None, **kwargs) -> None:
    if os.environ.get("MEMTRACK_DISABLE") == "1":
        return
    if tool_name not in TRIGGER_TOOLS:
        return
    try:
        if not _result_ok(result, status):
            return
        log = Path(os.environ.get("MEMTRACK_LOG", str(DEFAULT_LOG))).expanduser()
        _reconcile(tool_name, log, args)
    except Exception as exc:  # 记账失败绝不能冒泡到工具结果
        _write_error(f"hook:{tool_name}", exc)


def register(ctx) -> None:
    ctx.register_hook("post_tool_call", on_post_tool_call)
