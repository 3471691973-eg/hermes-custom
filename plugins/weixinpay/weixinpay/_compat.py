"""Hermes version tolerance for the 微信支付 plugin shell.

Supported window: every Hermes release from v2026.6.19 (0.17.0) to main (0.21.0,
2026-09). The pivot is v2026.8.13 (0.20.1): gateway message injection,
``on_unload``, ``get_config`` / ``ctx.state`` and ``register_system_prompt_section``
only exist from there. Nothing in this module calls a post-pivot API without
probing first, and nothing imports a private (``_foo``) name from Hermes.
"""

from __future__ import annotations

import atexit
from contextlib import contextmanager
import inspect
import logging
import os
import sys
from pathlib import Path
from typing import Any, Callable, Optional

log = logging.getLogger("weixinpay.compat")

PLUGIN_ID = "weixinpay"


# --- session identity -------------------------------------------------------

def _session_key_reader() -> Optional[Callable[..., str]]:
    """``get_current_session_key`` moved from ``tools.approval`` to
    ``tools.approval_context`` in the Sep-2026 decomposition; the old path is a
    compat shim until 2026-09-14. Try new first, then old."""
    for mod in ("tools.approval_context", "tools.approval"):
        try:
            module = __import__(mod, fromlist=["get_current_session_key"])
            fn = getattr(module, "get_current_session_key", None)
            if callable(fn):
                return fn
        except Exception:
            continue
    return None


def current_session_key() -> str:
    """The gateway routing key (``agent:main:telegram:dm:…``), or '' on the CLI.

    Must be called synchronously inside the tool thread: Hermes keeps it in a
    contextvar that does not follow threads or subprocesses.
    """
    fn = _session_key_reader()
    if fn is not None:
        try:
            value = fn(default="")
        except TypeError:
            try:
                value = fn()
            except Exception:
                value = ""
        except Exception:
            value = ""
        if isinstance(value, str) and value and value != "default":
            return value
        return ""
    env = os.environ.get("HERMES_SESSION_KEY", "")
    return env if env != "default" else ""


def async_delivery_supported() -> bool:
    """Hermes' own channel probe (v2026.7.1+): False for stateless api_server
    turns, one-shot runs and kanban workers. Absent on older releases, where
    none of those surfaces could reach a plugin tool — so absence means True."""
    try:
        from gateway.session_context import async_delivery_supported as probe  # type: ignore
    except Exception:
        return True
    try:
        return bool(probe())
    except Exception:
        return True


# --- ctx capability probes --------------------------------------------------

def cli_injection_available(ctx: Any) -> bool:
    """True when this process is an interactive ``hermes chat`` / TUI (the surface
    that sets ``PluginManager._cli_ref``). Attribute exists on every supported
    release; we only *read* it."""
    manager = getattr(ctx, "_manager", None)
    return getattr(manager, "_cli_ref", None) is not None


@contextmanager
def plugin_home_scope(ctx: Any):
    """Restore the owning profile when called from our bare reader thread.

    Never mutate os.environ: other profiles may be running in the same process.
    Older single-profile hosts have no override helpers; their process home must match.
    """
    home = getattr(getattr(ctx, "_manager", None), "home_path", None)
    if home is None:
        yield
        return
    try:
        from hermes_constants import set_hermes_home_override, reset_hermes_home_override
    except ImportError:
        if Path(home).resolve() != hermes_home().resolve():
            raise RuntimeError("cannot select the plugin's Hermes profile")
        yield
        return
    token = set_hermes_home_override(home)
    try:
        yield
    finally:
        reset_hermes_home_override(token)


def gateway_injection_allowed(ctx: Any) -> bool:
    """Read the actual consent gate, not ctx.get_config (which reads settings).

    The host's feature-detected checker is the same one inject_message uses.
    Unknown/unreadable consent fails closed; this never grants permission.
    """
    try:
        with plugin_home_scope(ctx):
            probe = getattr(ctx, "_gateway_injection_allowed", None)
            if callable(probe):
                return probe() is True
            from hermes_cli.config import load_config_readonly
            entry = (load_config_readonly() or {}).get("plugins", {}).get("entries", {}).get(PLUGIN_ID, {})
            return entry.get("allow_gateway_injection") is True
    except Exception as exc:
        log.warning("gateway injection permission unavailable: %s", exc)
        return False


def gateway_injection_available(ctx: Any) -> bool:
    """A live, compatible injector AND explicit profile-scoped consent."""
    manager = getattr(ctx, "_manager", None)
    return (bool(getattr(manager, "has_gateway_message_injector", False))
            and inject_accepts_session_key(ctx) and gateway_injection_allowed(ctx))


def inject_accepts_session_key(ctx: Any) -> bool:
    inject = getattr(ctx, "inject_message", None)
    if not callable(inject):
        return False
    try:
        return "session_key" in inspect.signature(inject).parameters
    except (TypeError, ValueError):
        return False


def async_delivery_possible(ctx: Any, session_key: str) -> bool:
    """The one decision handed to the sidecar as ``_meta.weixinpay.asyncDelivery``.

    A poll whose result cannot be injected is wasted; worse, on api_server the
    injection *succeeds* into a parallel session nobody sees. So: the channel
    must support async delivery, and we must have a queue to put the result on.
    """
    if not async_delivery_supported():
        return False
    if cli_injection_available(ctx):
        return True
    return bool(session_key) and gateway_injection_available(ctx)


# --- lifecycle / guidance / paths ------------------------------------------

def register_cleanup(ctx: Any, fn: Callable[[], None]) -> None:
    """``ctx.on_unload`` (0.20.1+) covers unload and hot reload; ``atexit`` is the
    only hook older releases offer for process exit."""
    if hasattr(ctx, "on_unload"):
        try:
            ctx.on_unload(fn)
            return
        except Exception as exc:  # pragma: no cover - defensive
            log.debug("on_unload registration failed (%s); falling back to atexit", exc)
    atexit.register(fn)


def register_guidance(ctx: Any, section_id: str, text: str, max_chars: int = 4000) -> str:
    """Install durable model guidance. Returns which mechanism was used.

    0.20.1+: a cache-safe system prompt section (frozen per session).
    Older: a ``pre_llm_call`` hook that injects the text into the first turn's
    user message — the only always-available injection point.
    """
    if hasattr(ctx, "register_system_prompt_section"):
        try:
            ctx.register_system_prompt_section(section_id, text, position="after_memory", max_chars=max_chars)
            return "system_prompt_section"
        except Exception as exc:
            log.warning("register_system_prompt_section failed (%s); falling back to pre_llm_call", exc)

    def _first_turn(is_first_turn: bool = False, **kwargs: Any):
        return {"context": text} if is_first_turn else None

    ctx.register_hook("pre_llm_call", _first_turn)
    return "pre_llm_call"


def hermes_home() -> Path:
    try:
        from hermes_constants import get_hermes_home  # type: ignore

        return Path(get_hermes_home())
    except Exception:
        override = os.environ.get("HERMES_HOME", "").strip()
        if override:
            return Path(override)
        if sys.platform == "win32":
            local = os.environ.get("LOCALAPPDATA", "").strip()
            return (Path(local) if local else Path.home() / "AppData" / "Local") / "hermes"
        return Path.home() / ".hermes"


def plugin_data_dir() -> Path:
    """``<HERMES_HOME>/plugin-data/weixinpay`` — the same directory every Hermes
    release treats as plugin-owned state (``plugins.plugin_storage`` formalised
    it in v2026.8.19; the path itself is older and stable)."""
    try:
        from plugins.plugin_storage import plugin_data_dir as sanctioned  # type: ignore

        return Path(sanctioned(PLUGIN_ID))
    except Exception:
        return hermes_home() / "plugin-data" / PLUGIN_ID


def hermes_version() -> str:
    try:
        from hermes_cli import __version__  # type: ignore

        return str(__version__)
    except Exception:
        return ""
