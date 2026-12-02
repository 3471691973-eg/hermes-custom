"""Session-bound, best-effort submission of sidecar results to Hermes."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import deque
from typing import Any, Callable, Dict, Optional

from ._compat import cli_injection_available, gateway_injection_available, plugin_home_scope

log = logging.getLogger("weixinpay.delivery")
FOLLOWUP_METHOD = "notifications/weixinpay/followup"
CANCEL_METHOD = "notifications/weixinpay/cancel"
FOLLOWUP_ROLE = "system"
# Covers the 10-minute poll plus sidecar startup and tools/call's 3-minute timeout.
# Also bounds records for intentionally silent terminal results. No persistence/retry.
DELIVERY_TTL_SECONDS = 15 * 60
MAX_QUEUED_FOLLOWUPS = 32


class DeliveryGuard:
    """Local lifecycle guard, NOT an atomic session pin inside Hermes.

    Each call has an opaque token. Closing a session invalidates its tokens before
    asking the sidecar to abort; a lost cancel frame can never re-enable a token.
    Records expire so silent failures do not accumulate for the process lifetime.
    """

    def __init__(self, cancel: Callable[[str], None]) -> None:
        self._lock = threading.RLock()
        self._wakeup = threading.Condition(self._lock)
        self._queue: deque = deque()
        self._worker: Optional[threading.Thread] = None
        self._pending: Dict[str, tuple] = {}
        self._closed: Dict[str, float] = {}
        self._stopped = False
        self._cancel = cancel
        self.ready = False

    def _prune(self) -> None:
        now = time.monotonic()
        self._pending = {k: v for k, v in self._pending.items() if v[2] > now}
        self._closed = {k: expiry for k, expiry in self._closed.items() if expiry > now}

    def capture(self, session_id: str, session_key: str) -> str:
        with self._lock:
            self._prune()
            if not self.ready or self._stopped or not session_id or session_id in self._closed:
                return ""
            token = uuid.uuid4().hex
            self._pending[token] = (session_id, session_key, time.monotonic() + DELIVERY_TTL_SECONDS)
            return token

    def finalize(self, session_id: Any = None, **kwargs: Any) -> None:
        if not isinstance(session_id, str) or not session_id:
            return
        with self._lock:
            self._prune()
            self._closed[session_id] = time.monotonic() + DELIVERY_TTL_SECONDS
            tokens = [k for k, v in self._pending.items() if v[0] == session_id]
            for token in tokens:
                del self._pending[token]
            self._queue = deque((ctx, p) for ctx, p in self._queue if p.get("hostSessionId") != session_id)
        for token in tokens:
            log.info("followup invalidated: session ended (delivery=%s)", token)
            self._cancel(token)

    def reset(self, session_id: Any = None, old_session_id: Any = None,
              platform: Any = None, **kwargs: Any) -> None:
        # Gateway passes old_session_id; session_id is the NEW session. The CLI
        # omits the old id, so invalidate only earlier CLI calls (empty route key).
        if old_session_id:
            self.finalize(old_session_id)
        elif platform == "cli" and session_id:
            with self._lock:
                old_ids = {v[0] for v in self._pending.values() if not v[1] and v[0] != session_id}
            for old_id in old_ids:
                self.finalize(old_id)

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            self._pending.clear()
            self._closed.clear()
            self._queue.clear()
            self._wakeup.notify_all()
        # Never join here: an in-flight host call cannot be safely interrupted.
        # The daemon exits when that call returns, or immediately if it is idle.

    def current(self, params: Dict[str, Any]) -> bool:
        with self._lock:
            self._prune()
            token = params.get("deliveryToken")
            expected = self._pending.get(token) if isinstance(token, str) else None
            return (not self._stopped and expected is not None and
                    expected[:2] == (params.get("hostSessionId"), params.get("sessionKey")))

    def enqueue(self, ctx: Any, params: Dict[str, Any]) -> bool:
        """Non-blocking admission only; True is not a host submission receipt."""
        with self._lock:
            if not self.current(params):
                log.warning("followup discarded: stale or unbound (delivery=%s)", params.get("deliveryToken"))
                return False
            if len(self._queue) >= MAX_QUEUED_FOLLOWUPS:
                log.warning("followup discarded: queue full (delivery=%s)", params.get("deliveryToken"))
                return False
            if self._worker is None:
                worker = threading.Thread(target=self._run, name="weixinpay-followup", daemon=True)
                # Start under the state lock so concurrent enqueues cannot spawn two workers.
                worker.start()
                self._worker = worker
            self._queue.append((ctx, dict(params)))
            self._wakeup.notify()
            return True

    def _run(self) -> None:
        while True:
            with self._wakeup:
                while not self._queue and not self._stopped:
                    self._wakeup.wait()
                if self._stopped:
                    return
                ctx, params = self._queue.popleft()
            try:
                self.submit(ctx, params)
            except Exception:
                log.exception("followup worker failed (delivery=%s)", params.get("deliveryToken"))

    def submit(self, ctx: Any, params: Dict[str, Any]) -> bool:
        """Worker-only synchronous submission; never hold state locks across host code."""
        if not self.current(params):
            log.warning("followup discarded: stale or unbound (delivery=%s)", params.get("deliveryToken"))
            return False
        # Keep the token: the same payment may have a subsequent update prompt.
        return deliver_followup(ctx, params, can_submit=lambda: self.current(params))


def deliver_followup(ctx: Any, params: Dict[str, Any], *,
                     can_submit: Optional[Callable[[], bool]] = None) -> bool:
    """True means submitted to Hermes; it is NOT a model/channel delivery receipt."""
    # Hermes logging does not run core's sid redactor; correlate with our opaque token only.
    identity = "delivery=%s kind=%s" % (params.get("deliveryToken"), params.get("kind"))
    text = params.get("text")
    if not isinstance(text, str) or not text.strip():
        log.warning("followup without text ignored (%s)", identity)
        return False
    session_key = params.get("sessionKey")
    kwargs: Dict[str, Any] = {}
    try:
        with plugin_home_scope(ctx):
            if not cli_injection_available(ctx):
                if not isinstance(session_key, str) or not session_key or not gateway_injection_available(ctx):
                    log.error("followup rejected: gateway unavailable or not authorized (%s)", identity)
                    return False
                kwargs["session_key"] = session_key
            # Consent/profile checks may run host code too. Recheck lifecycle after them.
            # This is best-effort: Hermes offers no atomic session pin with injection.
            if can_submit is not None and not can_submit():
                log.warning("followup discarded before injection: stale or unbound (%s)", identity)
                return False
            ok = bool(ctx.inject_message(text, role=FOLLOWUP_ROLE, **kwargs))
    except Exception as exc:
        log.error("followup submission raised (%s): %s", identity, exc)
        return False
    if ok:
        log.info("followup scheduled; final delivery unknown (%s)", identity)
    else:
        log.error("followup submission rejected by Hermes (%s)", identity)
    return ok
