"""Probe: a session boundary must cancel pending clarify entries.

Run with the hermes-agent venv from the checkout root:
    venv/bin/python ~/.hermes/skills/devops/hermes-gateway-maintenance/scripts/probe_clarify_boundary.py

Exits non-zero with an AssertionError naming the broken invariant. Intended as the
before/after proof for a boundary-cleanup patch: it FAILS while a pending clarify
survives the funnel and passes once the funnel clears it.
"""
import sys

REPO = "/home/ubuntu/.hermes/hermes-agent"
sys.path.insert(0, REPO)

from gateway.config import Platform  # noqa: E402
from gateway.session import SessionSource, build_session_key  # noqa: E402
from tools import clarify_gateway as cg  # noqa: E402


def make_source(chat="c1"):
    return SessionSource(platform=Platform.WEIXIN, user_id="u1", chat_id=chat,
                         user_name="probe", chat_type="dm")


def make_runner():
    from gateway.run import GatewayRunner

    r = object.__new__(GatewayRunner)
    r._pending_approvals = {}
    r._update_prompt_pending = {}
    r._pending_skills_reload_notes = {}
    r._agent_cache_lock = None
    return r


def main():
    runner = make_runner()
    key = build_session_key(make_source())
    other_key = build_session_key(make_source("c2"))

    entry = cg.register("probe-A", key, "which database?", None)  # open-ended -> text mode
    cg.register("probe-B", other_key, "which database?", None)
    assert cg.get_pending_for_session(key, include_choice_prompts=True) is not None, "precondition"

    runner._clear_conversation_scope(key, reason="session_reset")
    assert cg.get_pending_for_session(key, include_choice_prompts=True) is None, (
        "stale clarify survived the session boundary")
    print("ok  pending clarify cleared on session boundary")

    assert cg.attempt_text_response_for_session(key, "unrelated follow-up") == cg.TEXT_NO_PENDING, (
        "next message is still swallowed by a stale prompt")
    print("ok  next text routes as a normal turn")

    assert cg.get_pending_for_session(other_key, include_choice_prompts=True) is not None, (
        "sibling session's pending clarify was cleared")
    print("ok  sibling session unaffected")

    assert entry.event.is_set(), "blocked waiter not released (turn hangs to the clarify timeout)"
    print("ok  blocked waiter released")

    cg.clear_session(other_key)
    print("ALL OK")


if __name__ == "__main__":
    main()
