"""Node sidecar management + minimal stdio MCP client.

The sidecar (``dist/mcp-server.mjs``) is a standard MCP server: newline-delimited
JSON-RPC 2.0 over stdin/stdout. This module speaks just enough of it —
``initialize``, ``notifications/initialized``, ``tools/list``, ``tools/call`` —
and forwards every server→client notification to a callback. No third-party
dependencies: Hermes' Python environment is not ours to install into.

Threading: one daemon reader thread owns stdout, one owns stderr; writes are
serialised by a lock; responses are matched to requests by id. Tool calls may
run concurrently (Hermes executes tools on a thread pool).
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, Optional

log = logging.getLogger("weixinpay.sidecar")

PROTOCOL_VERSION = "2024-11-05"
DEFAULT_CALL_TIMEOUT = 180.0
# core's runInstaller allows 10 minutes; leave time for result handling and IPC.
SELF_UPDATE_CALL_TIMEOUT = 11 * 60.0
INIT_TIMEOUT = 30.0
NODE_ENV = "WECHATPAY_HERMES_NODE"
MIN_NODE_MAJOR = 22


class SidecarError(RuntimeError):
    """Raised when the sidecar cannot be started or a request fails at the transport level."""


def _well_known_node_candidates(env: Dict[str, str]) -> list:
    """Where Node usually lives when it is NOT on PATH — Hermes started from a GUI,
    a gateway service unit, or a login shell that never sourced nvm. Mirrors what
    the Photon / zalo community plugins probe; order is a preference, the version
    check below decides."""
    home = Path(env.get("HOME") or env.get("USERPROFILE") or Path.home())
    out: list = []
    if sys.platform == "win32":
        for base in (env.get("ProgramFiles"), env.get("ProgramFiles(x86)"), env.get("LOCALAPPDATA")):
            if base:
                out.append(Path(base) / "nodejs" / "node.exe")
        out.append(home / "AppData" / "Roaming" / "fnm" / "node.exe")
    else:
        out += [
            Path("/opt/homebrew/bin/node"),
            Path("/usr/local/bin/node"),
            Path("/usr/bin/node"),
            home / ".volta" / "bin" / "node",
            home / ".local" / "bin" / "node",
        ]
        nvm = Path(env.get("NVM_DIR") or (home / ".nvm")) / "versions" / "node"
        if nvm.is_dir():
            out += sorted((d / "bin" / "node" for d in nvm.iterdir()), reverse=True)
        fnm = home / ".local" / "share" / "fnm" / "node-versions"
        if fnm.is_dir():
            out += sorted((d / "installation" / "bin" / "node" for d in fnm.iterdir()), reverse=True)
    return [str(p) for p in out if p.is_file()]


def resolve_node(env: Optional[Dict[str, str]] = None) -> str:
    """Path to a Node >= 22 binary.

    Order: ``WECHATPAY_HERMES_NODE`` (trusted as-is) → ``node`` on PATH → the
    well-known install locations above. The first candidate whose ``--version``
    reports a major >= 22 wins; a PATH node that is too old does not block a
    newer nvm/homebrew one further down the list.
    """
    env = env if env is not None else dict(os.environ)
    explicit = (env.get(NODE_ENV) or "").strip()
    if explicit:
        return explicit
    candidates: list = []
    found = shutil.which("node", path=env.get("PATH"))
    if found:
        candidates.append(found)
    candidates += [c for c in _well_known_node_candidates(env) if c not in candidates]
    too_old: list = []
    for cand in candidates:
        major = node_major(cand)
        if major is None:
            continue
        if major >= MIN_NODE_MAJOR:
            return cand
        too_old.append(f"{cand} (v{major})")
    detail = f"已找到但版本过低：{', '.join(too_old)}。" if too_old else "PATH 与常见安装位置（Homebrew / nvm / volta / fnm）都没有找到 node。"
    raise SidecarError(
        f"微信支付插件需要 Node.js >= {MIN_NODE_MAJOR}。{detail}"
        f"请从 https://nodejs.org 安装 LTS 版本，或用环境变量 {NODE_ENV} 指定 node 路径后重启 Hermes。"
    )


def node_major(node: str) -> Optional[int]:
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10, check=False).stdout
    except Exception:
        return None
    text = out.strip().lstrip("v")
    try:
        return int(text.split(".")[0])
    except (ValueError, IndexError):
        return None


class Sidecar:
    """One long-lived sidecar process + MCP client."""

    def __init__(
        self,
        server_path: Path,
        *,
        env: Dict[str, str],
        on_notification: Callable[[str, Dict[str, Any]], None],
        node: Optional[str] = None,
        call_timeout: float = DEFAULT_CALL_TIMEOUT,
        cwd: Optional[Path] = None,
    ) -> None:
        self.server_path = Path(server_path)
        self.env = env
        # Run from the plugin-data dir, never from the plugin directory: Hermes'
        # hosted images mount the plugin tree read-only (EROFS), and nothing
        # the sidecar or the CLI drops beside its cwd may land there.
        self.cwd = Path(cwd) if cwd is not None else self.server_path.parent
        self.on_notification = on_notification
        self.node = node
        self.call_timeout = call_timeout
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._write_lock = threading.Lock()
        self._pending: Dict[int, "_Pending"] = {}
        self._pending_lock = threading.Lock()
        self._next_id = 1
        self._closed = threading.Event()
        self.instructions: str = ""
        self.server_info: Dict[str, Any] = {}

    # -- lifecycle -----------------------------------------------------------

    def start(self) -> None:
        if not self.server_path.is_file():
            raise SidecarError(f"侧车产物缺失：{self.server_path}（请重新安装微信支付插件）")
        node = self.node or resolve_node(self.env)
        major = node_major(node)
        if major is not None and major < MIN_NODE_MAJOR:
            raise SidecarError(
                f"Node.js 版本过低（{node} 是 v{major}）：微信支付插件需要 Node.js >= {MIN_NODE_MAJOR}。"
                f"请升级，或用环境变量 {NODE_ENV} 指定更新的 node 路径。"
            )
        try:
            self.cwd.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        try:
            self._proc = subprocess.Popen(
                [node, str(self.server_path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=self.env,
                cwd=str(self.cwd if self.cwd.is_dir() else self.server_path.parent),
                start_new_session=True,
            )
        except OSError as exc:
            raise SidecarError(f"无法启动微信支付侧车：{exc}") from exc
        threading.Thread(target=self._read_stdout, name="weixinpay-sidecar-stdout", daemon=True).start()
        threading.Thread(target=self._read_stderr, name="weixinpay-sidecar-stderr", daemon=True).start()
        init = self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "hermes-weixinpay", "version": "1"},
            },
            timeout=INIT_TIMEOUT,
        )
        self.instructions = str(init.get("instructions") or "")
        self.server_info = dict(init.get("serverInfo") or {})
        self.notify("notifications/initialized", {})
        log.info("sidecar ready: %s", self.server_info)

    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None and not self._closed.is_set()

    def close(self, grace: float = 3.0) -> None:
        self._closed.set()
        proc = self._proc
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass
        try:
            proc.wait(timeout=grace)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=grace)
            except Exception:
                pass
        for stream in (proc.stdout, proc.stderr):
            try:
                if stream:
                    stream.close()
            except Exception:
                pass
        self._fail_all_pending(SidecarError("sidecar closed"))

    # -- protocol -------------------------------------------------------------

    def list_tools(self) -> list:
        return list(self.request("tools/list", {}).get("tools") or [])

    def call_tool(self, name: str, arguments: Dict[str, Any], meta: Dict[str, Any]) -> Dict[str, Any]:
        params: Dict[str, Any] = {"name": name, "arguments": arguments, "_meta": {"weixinpay": meta}}
        timeout = max(self.call_timeout, SELF_UPDATE_CALL_TIMEOUT) if name == "weixinpay_self_update" else self.call_timeout
        return self.request("tools/call", params, timeout=timeout)

    def request(self, method: str, params: Dict[str, Any], timeout: Optional[float] = None) -> Dict[str, Any]:
        if not self.alive():
            raise SidecarError("sidecar is not running")
        with self._pending_lock:
            req_id = self._next_id
            self._next_id += 1
            pending = _Pending()
            self._pending[req_id] = pending
        self._write({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        if not pending.done.wait(timeout if timeout is not None else self.call_timeout):
            with self._pending_lock:
                self._pending.pop(req_id, None)
            raise SidecarError(f"sidecar request timed out: {method}")
        if pending.error is not None:
            raise SidecarError(f"{method} failed: {pending.error}")
        return pending.result or {}

    def notify(self, method: str, params: Dict[str, Any]) -> None:
        self._write({"jsonrpc": "2.0", "method": method, "params": params})

    # -- transport ------------------------------------------------------------

    def _write(self, msg: Dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None:
            raise SidecarError("sidecar stdin unavailable")
        data = (json.dumps(msg, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        with self._write_lock:
            try:
                proc.stdin.write(data)
                proc.stdin.flush()
            except (BrokenPipeError, OSError, ValueError) as exc:
                raise SidecarError(f"sidecar stdin write failed: {exc}") from exc

    def _read_stdout(self) -> None:
        proc = self._proc
        assert proc is not None and proc.stdout is not None
        try:
            for raw in proc.stdout:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    log.warning("sidecar emitted non-JSON on stdout: %.200s", line)
                    continue
                self._dispatch(msg)
        except Exception as exc:  # pragma: no cover - reader must never die noisily
            log.debug("sidecar stdout reader stopped: %s", exc)
        finally:
            self._closed.set()
            self._fail_all_pending(SidecarError("sidecar exited"))

    def _read_stderr(self) -> None:
        proc = self._proc
        assert proc is not None and proc.stderr is not None
        try:
            for raw in proc.stderr:
                log.debug("[sidecar] %s", raw.decode("utf-8", errors="replace").rstrip())
        except Exception:
            pass

    def _dispatch(self, msg: Any) -> None:
        if not isinstance(msg, dict):
            return
        if "id" in msg and ("result" in msg or "error" in msg):
            try:
                req_id = int(msg["id"])
            except (TypeError, ValueError):
                return
            with self._pending_lock:
                pending = self._pending.pop(req_id, None)
            if pending is None:
                return
            if "error" in msg:
                err = msg["error"]
                pending.error = err.get("message") if isinstance(err, dict) else str(err)
            else:
                pending.result = msg.get("result") if isinstance(msg.get("result"), dict) else {}
            pending.done.set()
            return
        method = msg.get("method")
        if isinstance(method, str) and "id" not in msg:
            params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
            try:
                self.on_notification(method, params)
            except Exception:
                log.exception("notification handler failed for %s", method)
            return
        if isinstance(method, str) and "id" in msg:
            # Server→client request (sampling, roots, …): we support none.
            self._write(
                {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": f"unsupported: {method}"}}
            )

    def _fail_all_pending(self, exc: SidecarError) -> None:
        with self._pending_lock:
            items = list(self._pending.items())
            self._pending.clear()
        for _, pending in items:
            pending.error = str(exc)
            pending.done.set()


class _Pending:
    __slots__ = ("done", "result", "error")

    def __init__(self) -> None:
        self.done = threading.Event()
        self.result: Optional[Dict[str, Any]] = None
        self.error: Optional[str] = None


def python_executable_note() -> str:  # pragma: no cover - diagnostics only
    return f"python={sys.executable}"
