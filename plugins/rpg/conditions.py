"""RPG conditions: tied up / restrained agents cannot move until freed.

State lives in agent private_data under ``rpg_conditions``::

    {"rpg_conditions": {"restrained": true}}

Pieces:
- agent form section "Condition" (checkbox),
- a turn filter that drops the move step of a restrained agent,
- the ``untie_agent`` handler for an object action such as "untie" on ropes,
- ``condition_prompt_lines`` used by the combat prompt section.
"""

from __future__ import annotations

import json
from typing import Any

PRIVATE_KEY = "rpg_conditions"
HANDLER_ID = "untie_agent"
SECTION_ID = "condition"


def _blob(agent) -> dict[str, Any] | None:
    text = (getattr(agent, "private_data", "") or "").strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def is_restrained(agent) -> bool:
    if agent is None:
        return False
    blob = _blob(agent) or {}
    block = blob.get(PRIVATE_KEY)
    return isinstance(block, dict) and bool(block.get("restrained"))


def set_restrained(session, agent, restrained: bool) -> str | None:
    """Write the restrained flag. Returns an error message or None."""
    blob = _blob(agent)
    if blob is None:
        return f"{agent.name}'s private data is not JSON, so the condition cannot be changed."
    block = dict(blob.get(PRIVATE_KEY) or {})
    if restrained:
        block["restrained"] = True
    else:
        block.pop("restrained", None)
    if block:
        blob[PRIVATE_KEY] = block
    else:
        blob.pop(PRIVATE_KEY, None)
    text = json.dumps(blob, indent=2, sort_keys=True) if blob else ""
    result = session.set_entity_private_data(agent.id, text)
    return None if result.ok else result.message


# --- agent form -----------------------------------------------------------


def build_condition_section(session, entity) -> dict[str, Any]:
    del session
    return {
        "title": "Condition",
        "fields": [
            {
                "name": "restrained",
                "label": "Tied up / restrained (cannot move until freed)",
                "type": "checkbox",
                "value": is_restrained(entity),
                "hint": "Free them later with an object action using the untie_agent handler, or untick this.",
            }
        ],
    }


def _truthy(raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    return str(raw or "").strip().lower() in ("1", "true", "yes", "on")


def apply_condition_values(
    existing: dict[str, Any] | None, values: dict[str, Any]
) -> dict[str, Any] | None:
    block = dict(existing) if isinstance(existing, dict) else {}
    if _truthy(values.get("restrained")):
        block["restrained"] = True
    else:
        block.pop("restrained", None)
    return block or None


# --- turn filter ------------------------------------------------------------


def restrained_turn_filter(session, agent, turn):
    """Drop the move step for a restrained agent; everything else still happens."""
    del session
    if not is_restrained(agent) or not (getattr(turn, "move", None) or "").strip():
        return turn, None
    return (
        turn.model_copy(update={"move": None}),
        f"{agent.name} is tied up and cannot move.",
    )


# --- prompt -----------------------------------------------------------------


def condition_prompt_lines(agent) -> list[str]:
    if not is_restrained(agent):
        return []
    return ["- Condition: you are tied up. You cannot move until someone unties you."]


# --- untie handler ----------------------------------------------------------

PARAM_FIELDS = [
    {
        "name": "agent",
        "label": "Who gets untied (agent id)",
        "type": "text",
        "required": False,
        "placeholder": "blank = whoever is tied up on or next to this object",
    },
    {
        "name": "remove_object",
        "label": "Remove this object afterwards (cut ropes)",
        "type": "select",
        "options": [
            {"value": "yes", "label": "Yes"},
            {"value": "no", "label": "No (keep it, e.g. open shackles)"},
        ],
        "default": "yes",
    },
]
SUMMARY_TEMPLATE = "untie_agent {agent}"


def validate_untie_params(params: dict[str, str]) -> str | None:
    agent = (params.get("agent") or "").strip()
    if agent and not agent.startswith("agent_"):
        return "untie_agent: agent must be an agent id (agent_…) or blank."
    remove = (params.get("remove_object") or "yes").strip().lower()
    if remove not in ("yes", "no", "true", "false"):
        return "untie_agent: remove_object must be yes or no."
    return None


def _near(obj, other) -> bool:
    ox, oy = obj.position
    width = int(getattr(obj, "width", 1) or 1)
    height = int(getattr(obj, "height", 1) or 1)
    ax, ay = other.position
    dx = 0 if ox <= ax < ox + width else min(abs(ax - ox), abs(ax - (ox + width - 1)))
    dy = 0 if oy <= ay < oy + height else min(abs(ay - oy), abs(ay - (oy + height - 1)))
    return max(dx, dy) <= 1


def untie_agent(session, area, agent, obj, action) -> str | None:
    params = dict(getattr(action, "handler_params", None) or {})
    wanted = (params.get("agent") or "").strip()
    if wanted:
        captive = session.get_agent(wanted)
        if captive is None:
            return f"There is no {wanted} to untie."
        targets = [captive] if is_restrained(captive) else []
    else:
        targets = [
            other
            for other in area.agents
            if other.id != agent.id and is_restrained(other) and _near(obj, other)
        ]
    if not targets:
        return "Nobody here is tied up."
    for captive in targets:
        err = set_restrained(session, captive, False)
        if err:
            return err
    if (params.get("remove_object") or "yes").strip().lower() in ("yes", "true"):
        area.remove_object(obj.id)
    return None


def register(ctx) -> None:
    ctx.register_handler(
        HANDLER_ID,
        untie_agent,
        description="Untie or free a tied-up character (rescue a captive)",
        validate_params=validate_untie_params,
        param_fields=PARAM_FIELDS,
        summary_template=SUMMARY_TEMPLATE,
    )
    ctx.register_entity_form_section(
        "agent",
        SECTION_ID,
        build_condition_section,
        private_key=PRIVATE_KEY,
        apply_values=apply_condition_values,
    )
    ctx.register_turn_filter(restrained_turn_filter)
