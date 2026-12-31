"""RPG conditions: Rooted, Bound and Stunned, each with a turn count.

- Rooted: held in place (ropes, webs, grasping roots, a bear trap). The agent
  cannot move but can still talk, emote and act within reach.
- Bound: the agent cannot move or act; it can still talk, emote, look and
  listen. The scene says why (tied hand and foot, under a fallen tree, a patient
  held on the operating table).
- Stunned: the agent loses its whole turn (no LLM call) with a short message.

Turns count the affected agent's own turns: "rooted 2" lasts this agent's next
two turns, then wears off. ``0`` means "until removed" (untick it in the agent
dialog, or free the agent with untie).

State lives in agent private_data under ``rpg_conditions``::

    {"rpg_conditions": {"rooted": {"turns": 0, "untie": true},
                        "bound": {"turns": 0},
                        "stunned": {"turns": 1}}}

Ways to apply a condition:
- agent dialog → Game stats → Condition,
- weapon attacks: combat_attack "On hit: root / stun" fields,
- ``apply_condition`` handler on map objects (traps, cursed idols): affects
  whoever uses or triggers the object,
- ``apply_condition_to_target`` handler on carried items (rope → "tie_up"):
  becomes a turn verb aimed at another agent.

Ways to remove one: it runs out, untick it, the ``untie`` turn verb (any agent
next to someone who is rooted or bound with "others can untie" set, never
yourself), or the ``untie_agent`` handler on map objects such as ropes or a
fallen tree's "lift".
"""

from __future__ import annotations

import json
import sys
from typing import Any

from campaign_rpg_engine import AgentCompoundTurn
from campaign_rpg_engine.action_outcome import ActionOutcome

PRIVATE_KEY = "rpg_conditions"
SECTION_ID = "condition"
ROOTED = "rooted"
BOUND = "bound"
STUNNED = "stunned"
CONDITIONS = (ROOTED, BOUND, STUNNED)
HELD = (ROOTED, BOUND)  # held in place; untie / untie_agent free these

UNTIE_HANDLER_ID = "untie_agent"
APPLY_HANDLER_ID = "apply_condition"
APPLY_TO_TARGET_HANDLER_ID = "apply_condition_to_target"
UNTIE_VERB = "untie"

_CTX = None
_REGISTERED_ITEM_VERBS: set[str] = set()


# --- state ------------------------------------------------------------------


def _blob(agent) -> dict[str, Any] | None:
    text = (getattr(agent, "private_data", "") or "").strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _normalize(raw: Any) -> dict[str, Any] | None:
    """One condition entry → {"turns": int, ...} or None (not active)."""
    if raw is True:
        return {"turns": 0}
    if isinstance(raw, dict):
        try:
            turns = max(0, int(raw.get("turns", 0) or 0))
        except (TypeError, ValueError):
            turns = 0
        return {**raw, "turns": turns}
    return None


def get_conditions(agent) -> dict[str, dict[str, Any]]:
    if agent is None:
        return {}
    block = (_blob(agent) or {}).get(PRIVATE_KEY)
    if not isinstance(block, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for name in CONDITIONS:
        entry = _normalize(block.get(name))
        if entry is not None:
            out[name] = entry
    return out


def get_condition(agent, name: str) -> dict[str, Any] | None:
    return get_conditions(agent).get(name)


def is_rooted(agent) -> bool:
    return get_condition(agent, ROOTED) is not None


def is_bound(agent) -> bool:
    return get_condition(agent, BOUND) is not None


def is_held(agent) -> bool:
    """Rooted or bound: cannot move."""
    return is_rooted(agent) or is_bound(agent)


def is_stunned(agent) -> bool:
    return get_condition(agent, STUNNED) is not None


def _write(session, agent, conditions: dict[str, dict[str, Any]]) -> str | None:
    blob = _blob(agent)
    if blob is None:
        return f"{agent.name}'s private data is not JSON, so conditions cannot be changed."
    if conditions:
        blob[PRIVATE_KEY] = conditions
    else:
        blob.pop(PRIVATE_KEY, None)
    text = json.dumps(blob, indent=2, sort_keys=True) if blob else ""
    result = session.set_entity_private_data(agent.id, text)
    return None if result.ok else result.message


def apply_condition(
    session,
    agent,
    name: str,
    turns: int,
    *,
    untie: bool = False,
    during_own_turn: bool = False,
) -> str | None:
    """
    Apply *name* for *turns* of the agent's own turns (0 = until removed).

    The longer effect wins when one is already active (0 beats any number).
    *during_own_turn* (e.g. stepping on a trap) keeps the current turn from
    counting, so "rooted 2" still costs two whole turns.
    """
    if name not in CONDITIONS:
        return f"Unknown condition {name!r}."
    turns = max(0, int(turns))
    conditions = get_conditions(agent)
    current = conditions.get(name)
    if current is not None:
        cur = int(current["turns"])
        if cur == 0 or (turns != 0 and turns <= cur):
            if name in HELD and untie and not current.get("untie"):
                current["untie"] = True
                return _write(session, agent, conditions)
            return None
    entry: dict[str, Any] = {"turns": turns}
    if name in HELD and untie:
        entry["untie"] = True
    if during_own_turn and turns:
        entry["skip_tick"] = True
    conditions[name] = entry
    return _write(session, agent, conditions)


def clear_condition(session, agent, name: str) -> str | None:
    conditions = get_conditions(agent)
    if name not in conditions:
        return None
    conditions.pop(name)
    return _write(session, agent, conditions)


def describe(name: str, turns: int) -> str:
    if turns == 0:
        return f"{name} until freed"
    return f"{name} for {turns} turn{'s' if turns != 1 else ''}"


# --- turn hooks ---------------------------------------------------------------


def stunned_turn_override(session, agent):
    """Stunned agents lose the whole turn; no LLM call is made."""
    del session
    if not is_stunned(agent):
        return None, None
    turn = AgentCompoundTurn(reasoning="Stunned; this turn is lost.", action="none")
    return turn, f"{agent.name} is stunned and loses the turn."


def _object_distance(obj, position) -> int:
    ox, oy = obj.position
    width = int(getattr(obj, "width", 1) or 1)
    height = int(getattr(obj, "height", 1) or 1)
    ax, ay = position
    dx = 0 if ox <= ax < ox + width else min(abs(ax - ox), abs(ax - (ox + width - 1)))
    dy = 0 if oy <= ay < oy + height else min(abs(ay - oy), abs(ay - (oy + height - 1)))
    return max(dx, dy)


def _reach_problem(session, agent, turn) -> str | None:
    """Why the turn's action would need walking (None when it is in reach)."""
    from campaign_rpg_engine.grid import chebyshev_distance
    from campaign_rpg_engine.turn_verbs.phases import verb_turn_has_pathing
    from campaign_rpg_engine.turn_verbs.registry import (
        get_turn_verb_registration,
        resolve_verb_path_range,
    )

    area = session.get_area_for_agent(agent)
    target_id = (turn.target or "").strip()
    if area is None or not target_id:
        return None
    if turn.action == "interact":
        obj = area.get_object_by_id(target_id)
        if obj is None:
            return None
        action = obj.actions.get((turn.verb or "").strip())
        reach = int(getattr(action, "range", 1) or 0) if action is not None else 1
        if _object_distance(obj, agent.position) > reach:
            return f"{obj.name} is out of reach"
        return None
    if turn.action == "verb" and verb_turn_has_pathing(turn):
        target = area.get_agent_by_id(target_id)
        reg = get_turn_verb_registration((turn.verb or "").strip())
        if target is None or reg is None:
            return None
        reach = resolve_verb_path_range(session, agent, area, turn, reg)
        if reach is not None and chebyshev_distance(agent.position, target.position) > reach:
            return f"{target.name} is out of reach"
    return None


def rooted_turn_filter(session, agent, turn):
    """Drop movement for a rooted agent, including walking into range for an action.
    A bound agent can only talk (say, emote, look, listen)."""
    _ensure_item_verbs_for(session, agent)
    if is_bound(agent):
        notes = []
        update = {}
        if (getattr(turn, "move", None) or "").strip():
            update["move"] = None
        if turn.action not in (None, "none", "emote"):
            update.update({"action": "none", "target": None, "verb": None})
        if not update:
            return turn, None
        notes.append(f"{agent.name} is bound and can only talk.")
        return turn.model_copy(update=update), " ".join(notes)
    if not is_rooted(agent):
        return turn, None
    notes: list[str] = []
    update: dict[str, Any] = {}
    if (getattr(turn, "move", None) or "").strip():
        update["move"] = None
        notes.append(f"{agent.name} is rooted and cannot move.")
    problem = _reach_problem(session, agent, turn)
    if problem:
        update.update({"action": "none", "target": None, "verb": None})
        notes.append(f"{agent.name} is rooted; {problem}.")
    if not update:
        return turn, None
    return turn.model_copy(update=update), " ".join(notes)


def tick_after_turn(session, agent) -> None:
    """Count down timed conditions after the agent's own turn."""
    conditions = get_conditions(agent)
    if not conditions:
        return
    changed = False
    for name in list(conditions):
        entry = conditions[name]
        if entry.pop("skip_tick", False):
            changed = True
            continue
        turns = int(entry["turns"])
        if turns == 0:
            continue
        changed = True
        if turns <= 1:
            conditions.pop(name)
        else:
            entry["turns"] = turns - 1
    if changed:
        _write(session, agent, conditions)


# --- prompt -----------------------------------------------------------------


def _turns_text(turns: int) -> str:
    if turns == 0:
        return "until someone frees you"
    if turns == 1:
        return "this turn"
    return f"this turn and {turns - 1} more"


def status_tags(agent) -> list[str]:
    return list(get_conditions(agent))


def condition_prompt_lines(session, agent) -> list[str]:
    lines: list[str] = []
    bound_entry = get_condition(agent, BOUND)
    if bound_entry is not None:
        lines.append(
            f"- Condition: you are bound ({_turns_text(int(bound_entry['turns']))}). "
            "You cannot move or use anything; you can still talk, emote, look and listen."
        )
    rooted = get_condition(agent, ROOTED)
    if rooted is not None and bound_entry is None:
        lines.append(
            f"- Condition: you are rooted ({_turns_text(int(rooted['turns']))}). "
            "You cannot move; you can still talk and act within reach."
        )
    area = session.get_area_for_agent(agent) if session is not None else None
    if area is not None:
        from campaign_rpg_engine.grid import chebyshev_distance

        for other in area.agents:
            if other.id == agent.id:
                continue
            conds = get_conditions(other)
            if not conds:
                continue
            bound_other = conds.get(BOUND)
            rooted_other = bound_other or conds.get(ROOTED)
            states = []
            if bound_other is not None:
                states.append("bound")
            elif rooted_other is not None:
                states.append("tied up" if rooted_other.get("untie") else "held in place")
            if STUNNED in conds:
                states.append("stunned")
            line = f"- {other.name} ({other.id}) is {' and '.join(states)}."
            if (
                rooted_other is not None
                and rooted_other.get("untie")
                and chebyshev_distance(agent.position, other.position) <= 1
            ):
                line += (
                    f' You are next to them; to free them: "action": "verb", '
                    f'"verb": "{UNTIE_VERB}", "target": "{other.id}".'
                )
            lines.append(line)
    for verb, item, action in _item_condition_actions(session, agent):
        if _skill_problem(agent, item, action):
            continue  # not told about items it cannot use
        detail = describe(
            str(action.handler_params.get("condition") or ROOTED),
            _int(action.handler_params.get("turns")),
        )
        lines.append(
            f'- {item.get("name")}: "action": "verb", "verb": "{verb}", '
            f'"target": "<agent id>" (range {int(action.range or 1)}; {detail}).'
        )
    return lines


def player_turn_assist(session) -> list[dict[str, Any]]:
    """Untie rows for the player menus: everyone tied up in the acting agent's area.

    The untie verb walks the character over first, so distance does not
    matter here; a rooted character gets nothing (they cannot walk over).
    """
    agent_id = getattr(session, "active_agent_id", None)
    agent = session.get_agent(agent_id) if agent_id else None
    if agent is None or is_held(agent):
        return []
    area = session.get_area_for_agent(agent)
    if area is None:
        return []
    rows: list[dict[str, Any]] = []
    for other in area.agents:
        if other.id == agent.id:
            continue
        rooted = get_condition(other, BOUND) or get_condition(other, ROOTED)
        if rooted is not None and rooted.get("untie"):
            rows.append({"id": other.id, "label": f"Untie {other.name}", "verbs": [UNTIE_VERB]})
    return rows


# --- agent form ---------------------------------------------------------------


def _turns_field_value(entry: dict[str, Any] | None) -> str:
    return "" if entry is None else str(int(entry["turns"]))


def build_condition_section(session, entity) -> dict[str, Any]:
    del session
    conditions = get_conditions(entity)
    rooted = conditions.get(ROOTED)
    held = conditions.get(BOUND) or rooted
    return {
        "title": "Conditions",
        "hint": "Blank = not affected. A number = that many of this character's turns. 0 = until removed.",
        "fields": [
            {
                "name": "rooted",
                "label": "Rooted (turns)",
                "type": "number",
                "min": 0,
                "half": True,
                "value": _turns_field_value(rooted),
                "placeholder": "blank = no",
                "hint": "Held in place: tied up, webbed, trapped. Can still talk and act within reach.",
            },
            {
                "name": "bound",
                "label": "Bound (turns)",
                "type": "number",
                "min": 0,
                "half": True,
                "value": _turns_field_value(conditions.get(BOUND)),
                "placeholder": "blank = no",
                "hint": "Can't move or use things; can still talk. Under a tree, tied hand and foot, on the operating table.",
            },
            {
                "name": "stunned",
                "label": "Stunned (turns)",
                "type": "number",
                "min": 0,
                "half": True,
                "value": _turns_field_value(conditions.get(STUNNED)),
                "placeholder": "blank = no",
                "hint": "Loses the whole turn.",
            },
            {
                "name": "rooted_untie",
                "label": "Others next to them can untie them (rooted or bound)",
                "type": "checkbox",
                "value": bool(held and held.get("untie")),
            },
        ],
    }


def _parse_turns(raw: Any) -> int | None:
    text = str(raw if raw is not None else "").strip()
    if not text:
        return None
    try:
        return max(0, int(float(text)))
    except ValueError:
        return None


def _truthy(raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    return str(raw or "").strip().lower() in ("1", "true", "yes", "on")


def apply_condition_values(
    existing: dict[str, Any] | None, values: dict[str, Any]
) -> dict[str, Any] | None:
    block: dict[str, Any] = {}
    for name in CONDITIONS:
        turns = _parse_turns(values.get(name))
        if turns is None:
            continue
        entry: dict[str, Any] = {"turns": turns}
        if name in HELD and _truthy(values.get("rooted_untie")):
            entry["untie"] = True
        block[name] = entry
    del existing
    return block or None


# --- handlers ---------------------------------------------------------------


def _int(raw: Any, default: int = 0) -> int:
    try:
        return max(0, int(str(raw).strip() or default))
    except (TypeError, ValueError):
        return default


_CONDITION_OPTIONS = [
    {"value": ROOTED, "label": "Rooted (cannot move)"},
    {"value": BOUND, "label": "Bound (can only talk)"},
    {"value": STUNNED, "label": "Stunned (loses turns)"},
]
_YES_NO = [{"value": "no", "label": "No"}, {"value": "yes", "label": "Yes"}]

APPLY_PARAM_FIELDS = [
    {
        "name": "condition",
        "label": "Condition",
        "type": "select",
        "options": _CONDITION_OPTIONS,
        "default": ROOTED,
    },
    {
        "name": "turns",
        "label": "Turns (0 = until removed)",
        "type": "number",
        "default": "1",
    },
    {
        "name": "untie",
        "label": "Rooted or bound: others next to them can untie them",
        "type": "select",
        "options": _YES_NO,
        "default": "no",
    },
]
APPLY_TO_TARGET_PARAM_FIELDS = [
    *APPLY_PARAM_FIELDS[:2],
    {**APPLY_PARAM_FIELDS[2], "default": "yes"},
    {
        "name": "requires_skill",
        "label": "Requires skill (blank = anyone), e.g. rope use 1",
        "type": "text",
        "required": False,
        "placeholder": "rope use 1",
    },
]


def _skill_problem(agent, item, action) -> str | None:
    requirements = sys.modules.get("studio_plugin_rpg.combat.requirements")
    if requirements is None:
        return None
    return requirements.action_problem(agent, item, action)


UNTIE_PARAM_FIELDS = [
    {
        "name": "agent",
        "label": "Who gets untied (agent id)",
        "type": "text",
        "required": False,
        "placeholder": "blank = whoever is rooted on or next to this object",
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


def validate_apply_params(params: dict[str, str]) -> str | None:
    if (params.get("condition") or ROOTED).strip() not in CONDITIONS:
        return "condition must be rooted, bound or stunned."
    raw = str(params.get("turns", "1")).strip() or "0"
    if not raw.lstrip("-").isdigit() or int(raw) < 0:
        return "turns must be a whole number, 0 or more (0 = until removed)."
    return None


def validate_untie_params(params: dict[str, str]) -> str | None:
    agent = (params.get("agent") or "").strip()
    if agent and not agent.startswith("agent_"):
        return "untie_agent: agent must be an agent id (agent_…) or blank."
    remove = (params.get("remove_object") or "yes").strip().lower()
    if remove not in ("yes", "no", "true", "false"):
        return "untie_agent: remove_object must be yes or no."
    return None


def apply_condition_handler(session, area, agent, obj, action) -> str | None:
    """Map object / trap: the agent who uses or triggers it gets the condition."""
    del area, obj
    params = dict(getattr(action, "handler_params", None) or {})
    return apply_condition(
        session,
        agent,
        (params.get("condition") or ROOTED).strip(),
        _int(params.get("turns"), 1),
        untie=_truthy(params.get("untie")),
        during_own_turn=True,
    )


def apply_to_target_stub(session, area, agent, obj, action) -> str | None:
    del session, area, agent, obj, action
    return (
        "Carry this item and use its action as a turn verb on another agent "
        '("action": "verb", "verb": "<action name>", "target": "<agent id>").'
    )


def untie_agent(session, area, agent, obj, action) -> str | None:
    params = dict(getattr(action, "handler_params", None) or {})
    wanted = (params.get("agent") or "").strip()
    if wanted:
        captive = session.get_agent(wanted)
        if captive is None:
            return f"There is no {wanted} to untie."
        targets = [captive] if is_held(captive) else []
    else:
        targets = [
            other
            for other in area.agents
            if is_held(other) and _object_distance(obj, other.position) <= 1
        ]
    if any(t.id == agent.id for t in targets):
        return "You cannot untie yourself; someone else has to free you."
    if not targets:
        return "Nobody here is held in place."
    for captive in targets:
        for name in HELD:
            err = clear_condition(session, captive, name)
            if err:
                return err
    if (params.get("remove_object") or "yes").strip().lower() in ("yes", "true"):
        area.remove_object(obj.id)
    return None


# --- turn verbs ---------------------------------------------------------------


def _target_from_turn(turn) -> str | None:
    return (turn.target or "").strip() or None


def _validate_agent_target(verb: str):
    def validate(turn):
        target = (turn.target or "").strip()
        if not target.startswith("agent_"):
            return f"ERR:INVALID_TARGET: {verb} requires target agent id (agent_*)"
        return None

    return validate


def _range_unless_rooted(reach: int):
    def path_range(session, agent, area, turn):
        del session, area, turn
        return -1 if is_held(agent) else reach

    return path_range


def _in_same_area(session, agent, target_id: str):
    area = session.get_area_for_agent(agent)
    target = area.get_agent_by_id(target_id) if area is not None else None
    return area, target


def untie_verb(session, agent, area, turn):
    from campaign_rpg_engine.grid import chebyshev_distance

    del area
    target_id = (turn.target or "").strip()
    if target_id == agent.id:
        return "You cannot untie yourself; someone else has to free you."
    _area, target = _in_same_area(session, agent, target_id)
    if target is None:
        return f"{target_id} is not here."
    rooted = get_condition(target, BOUND) or get_condition(target, ROOTED)
    if rooted is None:
        return f"{target.name} is not tied up."
    if not rooted.get("untie"):
        return f"{target.name} is held by something you cannot untie."
    if chebyshev_distance(agent.position, target.position) > 1:
        return f"You need to be next to {target.name} to untie them."
    for name in HELD:
        err = clear_condition(session, target, name)
        if err:
            return err
    return ActionOutcome(
        result=f"You untie {target.name}. They are free to move.",
        passive_result=f"{agent.name} unties {target.name}.",
    )


def _condition_actions_in_items(items):
    """(verb, item, action) for items with apply_condition_to_target actions."""
    serialization = sys.modules.get("studio_plugin_rpg.inventory.serialization")
    if serialization is None:
        return []
    out = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        actions = serialization.deserialize_actions(item.get("actions"))
        for name, action in actions.items():
            if getattr(action, "handler_id", None) == APPLY_TO_TARGET_HANDLER_ID:
                out.append((str(name), item, action))
    return out


def _item_condition_actions(session, agent):
    inv = sys.modules.get("studio_plugin_rpg.inventory.state")
    if session is None or inv is None:
        return []
    return _condition_actions_in_items(inv.agent_items(session, agent.id))


def ensure_item_verbs_for_items(items) -> None:
    """Register turn verbs for item actions (called whenever an inventory changes)."""
    for verb, _item, _action in _condition_actions_in_items(items):
        _ensure_item_verb(verb)


def _target_is_helpless(session, target) -> bool:
    if is_stunned(target) or is_held(target):
        return True
    sheet = sys.modules.get("studio_plugin_rpg.combat.sheet")
    if sheet is not None:
        hp = sheet.get_hp_block(target).get("hp")
        if hp is not None and int(hp) <= 0:
            return True
    return False


def _make_item_verb_executor(verb: str):
    def executor(session, agent, area, turn):
        from campaign_rpg_engine.grid import chebyshev_distance

        del area
        match = next(
            (
                (item, action)
                for v, item, action in _item_condition_actions(session, agent)
                if v == verb
            ),
            None,
        )
        if match is None:
            return f"You are not carrying anything you can {verb} with."
        item, action = match
        skill = _skill_problem(agent, item, action)
        if skill:
            return skill
        target_id = (turn.target or "").strip()
        if target_id == agent.id:
            return f"You cannot {verb} yourself."
        _area, target = _in_same_area(session, agent, target_id)
        if target is None:
            return f"{target_id} is not here."
        reach = int(action.range or 1)
        if chebyshev_distance(agent.position, target.position) > reach:
            return f"{target.name} is too far away to {verb} (range {reach})."
        combat_state = sys.modules.get("studio_plugin_rpg.combat.state")
        if (
            combat_state is not None
            and combat_state.combat_active(session)
            and not _target_is_helpless(session, target)
        ):
            return (
                f"{target.name} is fighting back. In a fight you can only {verb} someone "
                "who is downed, stunned or already held in place."
            )
        params = dict(action.handler_params or {})
        name = (params.get("condition") or ROOTED).strip()
        turns = _int(params.get("turns"), 0)
        err = apply_condition(
            session,
            target,
            name,
            turns,
            untie=_truthy(params.get("untie", "yes")),
        )
        if err:
            return err
        item_name = str(item.get("name") or "item")
        result = (action.result or "").strip() or f"You {verb} {target.name} with {item_name}."
        passive = (
            action.passive_result or ""
        ).strip() or f"{agent.name} uses {item_name} on {target.name}."
        for key, value in (("target", target.name), ("actor", agent.name), ("object", item_name)):
            result = result.replace("{" + key + "}", value)
            passive = passive.replace("{" + key + "}", value)
        return ActionOutcome(
            result=f"{result} ({target.name} is {describe(name, turns)}.)", passive_result=passive
        )

    return executor


def _ensure_item_verb(verb: str) -> None:
    if _CTX is None or not verb or verb in _REGISTERED_ITEM_VERBS or verb == UNTIE_VERB:
        return
    _REGISTERED_ITEM_VERBS.add(verb)
    _CTX.register_turn_verb(
        verb,
        _make_item_verb_executor(verb),
        description=f"Use a carried item on another agent ({verb})",
        validate_turn=_validate_agent_target(verb),
        path_target_from_turn=_target_from_turn,
        path_range_from_turn=_range_unless_rooted(1),
    )


def _ensure_item_verbs_for(session, agent) -> None:
    for verb, _item, _action in _item_condition_actions(session, agent):
        _ensure_item_verb(verb)


def _ensure_all_item_verbs(session) -> None:
    inv = sys.modules.get("studio_plugin_rpg.inventory.state")
    if inv is None:
        return
    for agent_id in list((inv.ensure_inventory_state(session).get("by_agent") or {}).keys()):
        agent = session.get_agent(agent_id)
        if agent is not None:
            _ensure_item_verbs_for(session, agent)


def register(ctx) -> None:
    global _CTX
    _CTX = ctx
    _REGISTERED_ITEM_VERBS.clear()
    ctx.register_handler(
        UNTIE_HANDLER_ID,
        untie_agent,
        description="Free a rooted or bound character: untie a captive, cut a web, lift a fallen tree",
        validate_params=validate_untie_params,
        param_fields=UNTIE_PARAM_FIELDS,
        summary_template="untie_agent {agent}",
    )
    ctx.register_handler(
        APPLY_HANDLER_ID,
        apply_condition_handler,
        description="Root, bind or stun whoever uses or triggers this (bear trap, sticky web, cursed idol)",
        validate_params=validate_apply_params,
        param_fields=APPLY_PARAM_FIELDS,
        summary_template="apply {condition} {turns}",
    )
    ctx.register_handler(
        APPLY_TO_TARGET_HANDLER_ID,
        apply_to_target_stub,
        description="Carried item used on someone else: root, bind or stun them (rope → tie up)",
        validate_params=validate_apply_params,
        param_fields=APPLY_TO_TARGET_PARAM_FIELDS,
        summary_template="on target: {condition} {turns}",
    )
    ctx.register_turn_verb(
        UNTIE_VERB,
        untie_verb,
        description="Untie a tied-up agent next to you",
        validate_turn=_validate_agent_target(UNTIE_VERB),
        path_target_from_turn=_target_from_turn,
        path_range_from_turn=_range_unless_rooted(1),
    )
    ctx.register_entity_form_section(
        "agent",
        SECTION_ID,
        build_condition_section,
        private_key=PRIVATE_KEY,
        apply_values=apply_condition_values,
    )
    ctx.register_turn_override(stunned_turn_override)
    ctx.register_turn_filter(rooted_turn_filter)
    ctx.register_after_turn(tick_after_turn)
    ctx.register_token_status(lambda session, agent: status_tags(agent))

    def on_session_loaded(session, **payload):
        del payload
        _ensure_all_item_verbs(session)

    ctx.on("session_loaded", on_session_loaded)
