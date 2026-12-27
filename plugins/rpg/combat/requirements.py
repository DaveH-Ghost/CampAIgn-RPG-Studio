"""Optional "Requires skill" on item actions (heals, spells, weapon attacks, rope).

The action's ``requires_skill`` param holds skills in the same form as the
Skills box: ``divine magic 1`` or ``divine magic 1, healing 2``. Blank means
anyone can use it. Names ignore capitals and extra spaces.

Without the skill the action is refused with a clear message, and callers
leave it out of the join client menus and the AI prompt.
"""

from __future__ import annotations

import sys
from typing import Any

PARAM = "requires_skill"

FIELD = {
    "name": PARAM,
    "label": "Requires skill (blank = anyone), e.g. divine magic 1",
    "type": "text",
    "required": False,
    "placeholder": "divine magic 1",
}


def field(example: str) -> dict[str, Any]:
    """The form field with a fitting example (\"arcane magic 1\", \"rope use 1\")."""
    return {
        **FIELD,
        "label": f"Requires skill (blank = anyone), e.g. {example}",
        "placeholder": example,
    }


def _norm(name: str) -> str:
    return " ".join(str(name or "").lower().split())


def required_skills(params: dict[str, Any] | None) -> dict[str, int]:
    raw = str((params or {}).get(PARAM) or "").strip()
    if not raw:
        return {}
    form = sys.modules.get("studio_plugin_rpg.skills.form_section")
    if form is not None:
        parsed = form.parse_skills_text(raw)
    else:
        parsed = {}
        for piece in raw.split(","):
            head, _, tail = piece.strip().rpartition(" ")
            if tail.isdigit() and head:
                parsed[head] = int(tail)
            elif piece.strip():
                parsed[piece.strip()] = 1
    return {_norm(k): int(v) for k, v in parsed.items() if _norm(k)}


def _agent_skills(agent) -> dict[str, int]:
    skills_sheet = sys.modules.get("studio_plugin_rpg.skills.sheet")
    if skills_sheet is None:
        return {}
    raw = skills_sheet.get_sheet(agent).get("skills") or {}
    return {_norm(k): int(v) for k, v in raw.items()}


def problem(agent, thing: str, params: dict[str, Any] | None) -> str | None:
    """None if *agent* has every required skill, else why not."""
    needed = required_skills(params)
    if not needed:
        return None
    have = _agent_skills(agent)
    missing = [f"{name} {level}" for name, level in needed.items() if have.get(name, 0) < level]
    if not missing:
        return None
    return f"You don't know how to use {thing or 'that'} (needs {', '.join(missing)})."


def action_problem(agent, item: dict | None, action) -> str | None:
    """Same, for an item action (``thing`` = the item's name)."""
    name = str((item or {}).get("name") or "that")
    return problem(agent, name, dict(getattr(action, "handler_params", None) or {}))
