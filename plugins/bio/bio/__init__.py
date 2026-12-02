"""bio — one tool for the model-authored bio (``memories/USER.md``).

Why a tool instead of the built-in ``memory`` tool: the bio is a *narrative*
summary, not an append-only list of bullets. ``memory`` adds/merges entries one
at a time under a per-turn failure budget; ``bio`` rewrites the whole block in a
single call, which is what a "memory summary" needs (merge, drop, re-word).

All the safety rules (lock, backup, atomic replace, char cap, injection scan,
change log) live in ``~/.hermes/memory/biolib.py`` so the user-facing CLI
(``bioctl.py``) cannot drift from what this tool does.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

BIOLIB = Path.home() / ".hermes" / "memory" / "biolib.py"

SCHEMA: dict[str, Any] = {
    "name": "bio",
    "description": (
        "Read or rewrite the user's bio — the short model-authored profile injected into every system "
        "prompt (USER.md, hard char cap). Use action=read before editing, action=write to replace the whole "
        "bio with a merged/compressed version, action=edit to change one line. Saved facts that are not "
        "profile material belong in the memory provider, not here. A write lands on disk immediately but "
        "only reaches the prompt from the next session."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["read", "write", "edit"],
                "description": "read = show current bio + usage; write = replace it entirely; edit = one substring swap.",
            },
            "text": {
                "type": "string",
                "description": "New bio (action=write). One line per stable fact, separated by a blank-line-delimited section break '§' on its own line is NOT needed — plain newlines between entries are fine.",
            },
            "old_string": {"type": "string", "description": "Text to replace (action=edit). Must be unique."},
            "new_string": {"type": "string", "description": "Replacement text (action=edit)."},
            "reason": {"type": "string", "description": "Short note for the change log, e.g. 'dreaming: merged two lines'."},
        },
        "required": ["action"],
    },
}

def _lib_mod():
    """Load biolib fresh on every call: it is tiny, and this keeps edits to
    biolib / memmode / sensitive live without a gateway restart."""
    spec = importlib.util.spec_from_file_location("hermes_biolib", str(BIOLIB))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load biolib from {BIOLIB}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def handler(args, **_kw) -> str:
    try:
        lib = _lib_mod()
        action = str((args or {}).get("action") or "read").strip().lower()
        if action == "read":
            text = lib.read_normalized()
            return json.dumps(
                {
                    "success": True,
                    "usage": lib.usage(text),
                    "entries": len(lib.entries(text)),
                    "bio": text,
                    "path": str(lib.bio_path()),
                },
                ensure_ascii=False,
            )
        if action == "write":
            text = args.get("text") or ""
            return json.dumps(lib.write(text, reason=args.get("reason") or "bio:write"), ensure_ascii=False)
        if action == "edit":
            return json.dumps(
                lib.edit(args.get("old_string") or "", args.get("new_string") or "",
                         reason=args.get("reason") or "bio:edit"),
                ensure_ascii=False,
            )
        return json.dumps({"success": False, "error": f"unknown action {action!r}"}, ensure_ascii=False)
    except Exception as exc:  # never break the turn
        return json.dumps({"success": False, "error": f"bio tool failed: {exc}"}, ensure_ascii=False)


def register(ctx) -> None:
    ctx.register_tool(name="bio", toolset="bio", schema=SCHEMA, handler=handler)
