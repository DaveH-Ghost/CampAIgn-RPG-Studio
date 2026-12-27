"""skill_require handler: refuse an action unless the actor has a skill level.

Use it as the first step of a ``sequence``: "make specialty latte" =
skill_require barista 3 -> resource_adjust milk -1 -> spawn_from_template.
When the check fails the sequence stops and nothing after it runs.

The AI is told about locked actions around it ("needs barista 3, you have
barista 1"), so a junior maid knows to leave the latte to someone else.
"""

from __future__ import annotations

import sys
from typing import Any

sheet = sys.modules["studio_plugin_rpg.skills.sheet"]
state = sys.modules["studio_plugin_rpg.skills.state"]

HANDLER_ID = "skill_require"
SEQUENCE_ID = "sequence"
_MAX_STEPS = 20

PARAM_FIELDS = [
    {
        "name": "skill",
        "label": "Needs skill level (e.g. barista 3; several: barista 3, cooking 1)",
        "type": "text",
        "required": True,
        "placeholder": "barista 3",
    },
    {
        "name": "fail_result",
        "label": "Refusal text (blank = You need barista 3 for that (you have 1).)",
        "type": "textarea",
        "placeholder": "Only the head maid may use the big machine.",
    },
]

SUMMARY_TEMPLATE = "skill_require {skill}"


def _norm(name: str) -> str:
    return " ".join(str(name or "").lower().split())


def _parse(raw: Any) -> dict[str, int]:
    form = sys.modules["studio_plugin_rpg.skills.form_section"]
    return {_norm(k): int(v) for k, v in form.parse_skills_text(raw).items() if _norm(k)}


def validate_params(params: dict[str, str]) -> str | None:
    if not _parse(params.get("skill")):
        return "skill_require needs a skill, e.g. barista 3."
    return None


def agent_skills(agent) -> dict[str, int]:
    return {_norm(k): int(v) for k, v in (sheet.get_sheet(agent).get("skills") or {}).items()}


def missing(agent, raw: Any) -> list[tuple[str, int, int]]:
    """``[(skill, needed, have), ...]`` for each requirement *agent* falls short of."""
    have = agent_skills(agent)
    return [
        (name, level, have.get(name, 0))
        for name, level in _parse(raw).items()
        if have.get(name, 0) < level
    ]


def _describe_missing(short: list[tuple[str, int, int]]) -> str:
    return ", ".join(f"{name} {need} (you have {have})" for name, need, have in short)


def skill_require(session, area, agent, obj, action) -> str | None:
    del area, obj
    if session is None or not state.plugin_enabled(session):
        return "RPG plugin is not enabled."
    params = dict(action.handler_params or {})
    err = validate_params(params)
    if err:
        return err
    short = missing(agent, params.get("skill"))
    if not short:
        return None
    custom = str(params.get("fail_result") or "").strip()
    return custom or f"You need {_describe_missing(short)} for that."


# --- what the AI sees -----------------------------------------------------------


def requirements_of(action) -> str:
    """The skill text an action needs (its own, or a skill_require step in a sequence)."""
    params = dict(getattr(action, "handler_params", None) or {})
    handler = getattr(action, "handler_id", None)
    if handler == HANDLER_ID:
        return str(params.get("skill") or "")
    if handler != SEQUENCE_ID:
        return ""
    found = []
    for i in range(1, _MAX_STEPS + 1):
        if str(params.get(f"handler_{i}") or "").strip() == HANDLER_ID:
            found.append(str(params.get(f"{i}_skill") or ""))
    return ", ".join(x for x in found if x.strip())


def _carried(session, agent):
    """(name, actions) for carried items, when the inventory plugin is loaded."""
    inv = sys.modules.get("studio_plugin_rpg.inventory.state")
    ser = sys.modules.get("studio_plugin_rpg.inventory.serialization")
    if inv is None or ser is None:
        return []
    out = []
    for item in inv.agent_items(session, agent.id) or []:
        out.append((str(item.get("name") or "item"), ser.deserialize_actions(item.get("actions"))))
    return out


def missing_items(session, agent, action) -> list[str]:
    """Item names an action needs (inventory_require, own or as sequence steps) that *agent* lacks."""
    inv = sys.modules.get("studio_plugin_rpg.inventory.handlers")
    if inv is None:
        return []
    params = dict(getattr(action, "handler_params", None) or {})
    handler = getattr(action, "handler_id", None)
    names = []
    if handler == "inventory_require":
        names.append(str(params.get("item") or ""))
    elif handler == SEQUENCE_ID:
        for i in range(1, _MAX_STEPS + 1):
            if str(params.get(f"handler_{i}") or "").strip() == "inventory_require":
                names.append(str(params.get(f"{i}_item") or ""))
    return [n for n in names if n.strip() and inv.carried_index(session, agent.id, n) is None]


def locked_action_lines(session, agent, area) -> list[str]:
    """``- Espresso machine: make_latte (needs barista 3 (you have 1))`` for the prompt."""
    sources = []
    for obj in getattr(area, "objects", None) or []:
        if not getattr(obj, "hidden", False):
            sources.append((obj.name, obj.actions or {}))
    sources.extend(_carried(session, agent))
    lines = []
    for name, actions in sources:
        for verb, action in actions.items():
            if not getattr(action, "enabled", True) or getattr(action, "kind", "") == "trigger":
                continue
            needs = requirements_of(action)
            short = missing(agent, needs) if needs else []
            parts = [_describe_missing(short)] if short else []
            parts.extend(f"the {item}" for item in missing_items(session, agent, action))
            if parts:
                lines.append(f"- {name}: {verb} (needs {', '.join(parts)})")
    return lines
