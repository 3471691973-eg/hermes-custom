"""微信支付AI专属卡 — Hermes Agent plugin shell.

Thin by design (AGENTS.md P-3): this package registers tools, captures the
Hermes-side session facts, and moves JSON between Hermes and the Node sidecar
(``dist/mcp-server.mjs``). Every tool schema, every model-facing sentence and
every payment decision lives in the sidecar, which is the armored bundle.

Startup budget: Hermes runs plugin discovery on a background thread it expects
to finish in ~150 ms, and the interactive CLI validates its toolset list
against the live registry without waiting for that thread. A ``register()``
that blocks on the sidecar (Node start + armored bundle ≈ 0.8 s) therefore
makes Hermes print ``Warning: Unknown toolsets: weixinpay``. So the sidecar's
``tools/list`` + ``instructions`` are cached in the plugin-data directory after
the first successful boot; every later launch registers from that cache in
milliseconds and boots the sidecar in the background. The shipped plugin
directory still carries no plain-text tool wording (P-2): the cache is runtime
state next to the logs, invalidated whenever the sidecar bundle or the plugin
version changes.

Supported Hermes window: v2026.6.19 → main (see ``_compat.py``).
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import _compat
from ._delivery import CANCEL_METHOD, FOLLOWUP_METHOD, DeliveryGuard
from ._sidecar import INIT_TIMEOUT, Sidecar, SidecarError

log = logging.getLogger("weixinpay")

PLUGIN_DIR = Path(__file__).resolve().parent
SIDECAR_PATH = PLUGIN_DIR / "dist" / "mcp-server.mjs"
SKILLS_DIR = PLUGIN_DIR / "skills"
MANIFEST_PATH = PLUGIN_DIR / "plugin.yaml"
TOOLSET = "weixinpay"
GUIDANCE_SECTION_ID = "weixinpay.guardrails"

# Runtime cache of the sidecar's advertised surface (see module docstring).
MANIFEST_CACHE_NAME = "sidecar-manifest.json"
MANIFEST_CACHE_FORMAT = 1
# How long a tool call waits for a background boot before giving up.
SIDECAR_WAIT_TIMEOUT = INIT_TIMEOUT + 5.0

_state_lock = threading.Lock()
_sidecar: Optional[Sidecar] = None
# Background boot bookkeeping: set once the boot thread finished (success or
# failure); `_sidecar_error` carries the reason when it failed. `_generation`
# lets a hot reload disown a boot thread that is still running.
_sidecar_ready = threading.Event()
_sidecar_error: Optional[str] = None
_generation = 0
_delivery_guard: Optional[DeliveryGuard] = None


def _declared_tool_names() -> List[str]:
    """``provides_tools`` from plugin.yaml — the public tool names, used only to
    register unavailable placeholders when the sidecar cannot start."""
    try:
        text = MANIFEST_PATH.read_text(encoding="utf-8")
    except OSError:
        return []
    names: List[str] = []
    in_block = False
    for line in text.splitlines():
        if re.match(r"^provides_tools:\s*(#.*)?$", line):
            in_block = True
            continue
        if not in_block:
            continue
        item = re.match(r"^\s+-\s*([A-Za-z0-9_]+)\s*(#.*)?$", line)
        if item:
            names.append(item.group(1))
        elif line.strip() and not line.startswith(" "):
            break
    return names


def _plugin_version() -> str:
    """``version:`` from plugin.yaml (part of the cache fingerprint)."""
    try:
        m = re.search(r"^version:\s*['\"]?([^'\"\s#]+)", MANIFEST_PATH.read_text(encoding="utf-8"), re.M)
    except OSError:
        return ""
    return m.group(1) if m else ""


def _register_unavailable(ctx: Any, reason: str) -> int:
    """Sidecar could not start: still register the tools, hidden from the model by
    ``check_fn`` returning False, so ``hermes tools`` / the startup banner list the
    ``weixinpay`` toolset as unavailable instead of the plugin silently having no
    tools. The placeholder text is plumbing, not payment wording (BR-5)."""
    names = _declared_tool_names()
    unavailable = f"微信支付AI专属卡工具当前不可用：{reason}"

    def _never_available() -> bool:
        return False

    def _handler(args: Any, **kwargs: Any) -> str:
        return json.dumps({"error": unavailable}, ensure_ascii=False)

    for name in names:
        try:
            ctx.register_tool(
                name=name,
                toolset=TOOLSET,
                schema={"name": name, "description": unavailable, "parameters": {"type": "object", "properties": {}}},
                handler=_handler,
                check_fn=_never_available,
                is_async=False,
            )
        except Exception as exc:  # pragma: no cover - defensive
            log.debug("placeholder %s not registered: %s", name, exc)
    return len(names)


def _under_plugin_doctor() -> bool:
    """True inside `hermes plugins doctor` (temp home named hermes-plugin-doctor-*)."""
    return Path(os.environ.get("HERMES_HOME", "")).name.startswith("hermes-plugin-doctor-")


def _sidecar_env() -> Dict[str, str]:
    env = dict(os.environ)
    env["HERMES_HOME"] = str(_compat.hermes_home())
    env["WECHATPAY_HERMES_DATA_DIR"] = str(_compat.plugin_data_dir())
    env["WECHATPAY_HERMES_VERSION"] = _compat.hermes_version()
    return env


def _shutdown_sidecar() -> None:
    global _sidecar, _generation, _delivery_guard
    with _state_lock:
        sc, _sidecar = _sidecar, None
        _generation += 1  # disown any boot thread still running
        guard, _delivery_guard = _delivery_guard, None
    if guard is not None:
        guard.stop()
    if sc is not None:
        sc.close()


# --- manifest cache ---------------------------------------------------------


def _manifest_cache_path() -> Path:
    return _compat.plugin_data_dir() / MANIFEST_CACHE_NAME


def _sidecar_fingerprint() -> Optional[Dict[str, Any]]:
    """What the cache is keyed on: the sidecar bundle's identity (size + mtime)
    and the plugin version. Any reinstall / self-update changes both."""
    try:
        st = SIDECAR_PATH.stat()
    except OSError:
        return None
    return {
        "format": MANIFEST_CACHE_FORMAT,
        "plugin_version": _plugin_version(),
        "sidecar_size": st.st_size,
        "sidecar_mtime_ns": st.st_mtime_ns,
    }


def _load_manifest_cache() -> Optional[Dict[str, Any]]:
    """The cached surface when it exists AND matches the current sidecar; else None."""
    fingerprint = _sidecar_fingerprint()
    if fingerprint is None:
        return None
    try:
        data = json.loads(_manifest_cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("fingerprint") != fingerprint:
        return None
    tools = data.get("tools")
    if not isinstance(tools, list) or not tools or not all(isinstance(t, dict) and t.get("name") for t in tools):
        return None
    instructions = data.get("instructions")
    return {"tools": tools, "instructions": instructions if isinstance(instructions, str) else ""}


def _store_manifest_cache(tools: List[Dict[str, Any]], instructions: str) -> None:
    fingerprint = _sidecar_fingerprint()
    if fingerprint is None or not tools:
        return
    path = _manifest_cache_path()
    payload = {"fingerprint": fingerprint, "tools": tools, "instructions": instructions}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        log.debug("manifest cache not written: %s", exc)


def _same_surface(a: List[Dict[str, Any]], b: List[Dict[str, Any]], ia: str, ib: str) -> bool:
    return ia == ib and json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


# --- sidecar lifecycle ------------------------------------------------------


def _new_sidecar(ctx: Any, guard: DeliveryGuard) -> Sidecar:
    def on_notification(method: str, params: Dict[str, Any]) -> None:
        if method == FOLLOWUP_METHOD:
            guard.enqueue(ctx, params)
        else:
            log.debug("ignoring sidecar notification %s", method)

    with _compat.plugin_home_scope(ctx):
        env = _sidecar_env()
    return Sidecar(SIDECAR_PATH, env=env, on_notification=on_notification, cwd=Path(env["WECHATPAY_HERMES_DATA_DIR"]))


def _boot_in_background(ctx: Any, generation: int, cached_tools: List[Dict[str, Any]], cached_instructions: str, guard: DeliveryGuard) -> None:
    """Start the sidecar off Hermes' discovery thread. Tools are already
    registered from the cache; this only has to make `_sidecar` usable, then
    refresh the cache when the live surface drifted (takes effect next launch —
    Hermes has no re-registration API, and a drift only happens across a
    reinstall that already invalidates the fingerprint)."""
    global _sidecar, _sidecar_error
    sc = None
    try:
        sc = _new_sidecar(ctx, guard)
        sc.start()
        tools = sc.list_tools()
    except SidecarError as exc:
        if sc is not None:
            sc.close()
        with _state_lock:
            if generation == _generation:
                _sidecar_error = str(exc)
                _sidecar_ready.set()
        log.error("微信支付插件侧车启动失败：%s", exc)
        return
    except Exception as exc:  # pragma: no cover - defensive
        if sc is not None:
            sc.close()
        with _state_lock:
            if generation == _generation:
                _sidecar_error = f"{exc}"
                _sidecar_ready.set()
        log.exception("微信支付插件侧车启动异常")
        return
    with _state_lock:
        if generation != _generation:
            disowned = True
        else:
            disowned = False
            _sidecar = sc
            _sidecar_ready.set()
    if disowned:
        # A reload happened while we were booting: the new generation owns the
        # registration now, and this process must not keep polling.
        sc.close()
        return
    if not _same_surface(tools, cached_tools, sc.instructions, cached_instructions):
        log.warning("sidecar surface differs from the cached one — cache refreshed, effective at next Hermes start")
        _store_manifest_cache(tools, sc.instructions)
    log.info("sidecar ready in background (tools=%d)", len(tools))


def _await_sidecar() -> Sidecar:
    """The running sidecar, waiting for a background boot if one is in flight."""
    if not _sidecar_ready.wait(SIDECAR_WAIT_TIMEOUT):
        raise SidecarError("侧车启动超时")
    with _state_lock:
        sc, err = _sidecar, _sidecar_error
    if err is not None:
        raise SidecarError(err)
    if sc is None or not sc.alive():
        raise SidecarError("微信支付插件的侧车进程未运行，请重启 Hermes 后重试。")
    return sc


def _sidecar_available() -> bool:
    """`check_fn`: True while booting or running; False once the boot failed, so
    Hermes lists the toolset as unavailable (evaluated lazily, with a TTL)."""
    with _state_lock:
        return _sidecar_error is None


# --- tool plumbing ----------------------------------------------------------


def _result_to_json(result: Dict[str, Any]) -> str:
    """MCP ``CallToolResult`` → the JSON string a Hermes handler returns.

    ``structuredContent`` is the sidecar's canonical triple; the text block is
    the fallback when it is absent. A top-level ``error`` key is what Hermes
    treats as a failed call.
    """
    structured = result.get("structuredContent") if isinstance(result.get("structuredContent"), dict) else {}
    text = structured.get("text")
    if not isinstance(text, str):
        parts = [c.get("text", "") for c in result.get("content") or [] if isinstance(c, dict) and c.get("type") == "text"]
        text = "\n".join(p for p in parts if isinstance(p, str))
    is_error = bool(result.get("isError")) or bool(structured.get("isError"))
    payload: Dict[str, Any] = {"error": text} if is_error else {"text": text}
    for key in ("errorCode", "capabilities", "version"):
        if key in structured:
            payload[key] = structured[key]
    return json.dumps(payload, ensure_ascii=False)


def _make_handler(ctx: Any, tool_name: str, guard: DeliveryGuard):
    def handler(args: Any, **kwargs: Any) -> str:
        # Everything below runs in Hermes' tool thread: read the contextvars
        # NOW, before anything crosses a thread or process boundary.
        session_key = _compat.current_session_key()
        meta: Dict[str, Any] = {
            "sessionKey": session_key,
            "asyncDelivery": _compat.async_delivery_possible(ctx, session_key),
            "hostSessionId": str(kwargs.get("session_id") or ""),
            "taskId": str(kwargs.get("task_id") or ""),
        }
        if tool_name in ("weixinpay_pay", "weixinpay_register"):
            token = guard.capture(meta["hostSessionId"], session_key) if meta["asyncDelivery"] else ""
            meta["deliveryToken"] = token
            meta["asyncDelivery"] = bool(token)
        arguments = dict(args) if isinstance(args, dict) else {}
        try:
            sc = _await_sidecar()
        except SidecarError as exc:
            return json.dumps({"error": f"微信支付插件的侧车不可用：{exc}"}, ensure_ascii=False)
        try:
            if tool_name in ("weixinpay_pay", "weixinpay_register") and not guard.current(meta):
                meta["asyncDelivery"] = False
            result = sc.call_tool(tool_name, arguments, meta)
        except SidecarError as exc:
            log.error("%s failed: %s", tool_name, exc)
            return json.dumps({"error": f"微信支付插件内部错误：{exc}"}, ensure_ascii=False)
        except Exception as exc:  # never let an exception escape a handler
            log.exception("%s crashed", tool_name)
            return json.dumps({"error": f"微信支付插件内部错误：{exc}"}, ensure_ascii=False)
        return _result_to_json(result)

    handler.__name__ = f"weixinpay_handler_{tool_name}"
    return handler


def _hermes_schema(tool: Dict[str, Any]) -> Dict[str, Any]:
    """MCP tool → Hermes/OpenAI function schema."""
    params = tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else {"type": "object", "properties": {}}
    return {"name": tool["name"], "description": tool.get("description", ""), "parameters": params}


def _register_tools(ctx: Any, tools: List[Dict[str, Any]], guard: DeliveryGuard) -> int:
    count = 0
    for tool in tools:
        name = tool.get("name")
        if not isinstance(name, str) or not name:
            continue
        ctx.register_tool(
            name=name,
            toolset=TOOLSET,
            schema=_hermes_schema(tool),
            handler=_make_handler(ctx, name, guard),
            check_fn=_sidecar_available,
            is_async=False,  # True would cancel the sidecar's work when the tool returns
        )
        count += 1
    return count


def _register_skills(ctx: Any) -> int:
    if not SKILLS_DIR.is_dir():
        return 0
    count = 0
    for child in sorted(SKILLS_DIR.iterdir()):
        skill_md = child / "SKILL.md"
        if child.is_dir() and skill_md.is_file():
            try:
                ctx.register_skill(child.name, skill_md)
                count += 1
            except Exception as exc:
                log.warning("skill %s not registered: %s", child.name, exc)
    return count


def _register_surface(ctx: Any, tools: List[Dict[str, Any]], instructions: str, guard: DeliveryGuard) -> Dict[str, Any]:
    """Everything Hermes learns about us, from either the live sidecar or the cache."""
    try:
        ctx.register_hook("on_session_finalize", guard.finalize)
        ctx.register_hook("on_session_reset", guard.reset)
        guard.ready = True
    except Exception as exc:
        log.warning("session lifecycle hooks unavailable; automatic followup disabled: %s", exc)
    registered = _register_tools(ctx, tools, guard)
    skills = _register_skills(ctx)
    mechanism = _compat.register_guidance(ctx, GUIDANCE_SECTION_ID, instructions) if instructions else "none"
    _compat.register_cleanup(ctx, _shutdown_sidecar)
    return {"tools": registered, "skills": skills, "guidance": mechanism}


def _log_loaded(ctx: Any, summary: Dict[str, Any], source: str) -> None:
    log.info(
        "微信支付插件已加载：tools=%d skills=%d guidance=%s source=%s hermes=%s cli_injection=%s gateway_injection=%s",
        summary["tools"],
        summary["skills"],
        summary["guidance"],
        source,
        _compat.hermes_version() or "?",
        _compat.cli_injection_available(ctx),
        _compat.gateway_injection_available(ctx),
    )


def register(ctx: Any) -> None:
    """Hermes entry point — called once per (re)load."""
    global _sidecar, _sidecar_error, _generation, _delivery_guard

    _shutdown_sidecar()  # hot reload: never leave a previous sidecar polling

    def cancel(token: str) -> None:
        with _state_lock:
            sc = _sidecar if _delivery_guard is guard else None
        if sc is not None:
            try:
                sc.notify(CANCEL_METHOD, {"deliveryToken": token})
            except SidecarError as exc:
                log.warning("poll cancellation not sent (delivery=%s): %s", token, exc)

    guard = DeliveryGuard(cancel)
    _delivery_guard = guard
    with _state_lock:
        _sidecar_error = None
        _sidecar_ready.clear()
        generation = _generation

    # Warm path: register from the cache now, boot the sidecar off this thread.
    # `plugins doctor` always takes the cold path — it needs the sidecar stopped
    # before it returns and never calls a tool, so there is nothing to gain.
    cache = None if _under_plugin_doctor() else _load_manifest_cache()
    if cache is not None:
        summary = _register_surface(ctx, cache["tools"], cache["instructions"], guard)
        threading.Thread(
            target=_boot_in_background,
            args=(ctx, generation, cache["tools"], cache["instructions"], guard),
            name="weixinpay-sidecar-boot",
            daemon=True,
        ).start()
        _log_loaded(ctx, summary, "cache")
        return

    # Cold path (first launch after install / update, or the doctor): the
    # sidecar is the only source of the tool schemas — never a static file in
    # the plugin directory, which would be plain-text payment wording (P-2).
    sc = None
    try:
        sc = _new_sidecar(ctx, guard)
        sc.start()
    except Exception as exc:
        if sc is not None:
            sc.close()
        log.error("微信支付插件未加载：%s", exc)
        with _state_lock:
            _sidecar_error = str(exc)
            _sidecar_ready.set()
        _register_unavailable(ctx, str(exc))
        return
    try:
        tools = sc.list_tools()
    except SidecarError as exc:
        log.error("微信支付插件未加载：tools/list 失败：%s", exc)
        sc.close()
        with _state_lock:
            _sidecar_error = str(exc)
            _sidecar_ready.set()
        _register_unavailable(ctx, str(exc))
        return
    with _state_lock:
        _sidecar = sc
        _sidecar_ready.set()

    summary = _register_surface(ctx, tools, sc.instructions, guard)

    if _under_plugin_doctor():
        # `hermes plugins doctor` restores the registry and deletes its temporary
        # HERMES_HOME WITHOUT running on_unload. A sidecar still logging into
        # that home makes the cleanup fail with "Directory not empty", which the
        # doctor reports as a validation error. Registration is complete at this
        # point and doctor never calls a tool, so stop the sidecar now.
        log.info("plugin doctor detected — stopping the sidecar after registration")
        _shutdown_sidecar()
    else:
        _store_manifest_cache(tools, sc.instructions)

    _log_loaded(ctx, summary, "sidecar")
