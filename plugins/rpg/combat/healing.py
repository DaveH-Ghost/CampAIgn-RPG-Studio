"""Healing: ``combat_heal`` actions on carried items (potions, spellbooks, holy symbols).

An item action with handler ``combat_heal`` becomes a turn verb named after
the action (``drink``, ``cure_wounds``). Target = an agent id (yourself or
someone in range); targeting the item itself means yourself.

Params:
- ``heal``: dice, e.g. ``2d4+2``
- ``who``: ``self`` / ``others`` / ``anyone``
- ``cost_resource`` + ``cost_amount``: spend a resource (3 mana); refused if short
- ``use_up``: ``yes`` removes the item afterwards (potions)
Range = the action's range (default 1; ignored for ``self``).

Healing a downed character gets them back up (any pending execution on them
is called off). The dead cannot be healed. Works in and out of combat; in
combat it is your action like any other verb.
"""

from __future__ import annotations

import sys
from typing import Any

from campaign_rpg_engine.action_outcome import ActionOutcome
from campaign_rpg_engine.grid import chebyshev_distance

state = sys.modules["studio_plugin_rpg.combat.state"]
sheet = sys.modules["studio_plugin_rpg.combat.sheet"]
dice = sys.modules["studio_plugin_rpg.combat.dice"]
attack = sys.modules["studio_plugin_rpg.combat.attack"]

HANDLER_ID = "combat_heal"
WHO = ("anyone", "self", "others")
_CTX = None
_REGISTERED: set[str] = set()

PARAM_FIELDS = [
    {
        "name": "heal",
        "label": "Heals (dice, e.g. 2d4+2)",
        "type": "text",
        "required": True,
        "default": "2d4+2",
    },
    {
        "name": "who",
        "label": "Who can it heal",
        "type": "select",
        "options": [
            {"value": "anyone", "label": "Yourself or someone in range"},
            {"value": "self", "label": "Only yourself (potion)"},
            {"value": "others", "label": "Only someone else"},
        ],
        "default": "anyone",
    },
    {
        "name": "requires_skill",
        "label": "Requires skill (blank = anyone), e.g. divine magic 1",
        "type": "text",
        "required": False,
        "placeholder": "divine magic 1",
    },
    {
        "name": "area_radius",
        "label": "Area radius in tiles (0 = one person); heals you and allies around the target",
        "type": "number",
        "default": "0",
        "min": 0,
    },
    {
        "name": "cost_resource",
        "label": "Costs resource (blank = free), e.g. mana",
        "type": "text",
        "required": False,
    },
    {
        "name": "cost_amount",
        "label": "Cost amount",
        "type": "number",
        "required": False,
        "min": 0,
    },
    {
        "name": "use_up",
        "label": "Used up afterwards (potions)",
        "type": "select",
        "options": [{"value": "no", "label": "No"}, {"value": "yes", "label": "Yes"}],
        "default": "no",
    },
]


# --- shared helpers (also used by area attacks) --------------------------------


def _norm(name: str) -> str:
    return " ".join(str(name or "").lower().split())


def required_skills(params: dict[str, Any]) -> dict[str, int]:
    """``"divine magic 1, healing 2"`` -> ``{"divine magic": 1, "healing": 2}``."""
    raw = str(params.get("requires_skill") or "").strip()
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


def requirement_problem(agent, item: dict, params: dict[str, Any]) -> str | None:
    """None if *agent* has every skill the action needs, else why not."""
    needed = required_skills(params)
    if not needed:
        return None
    have = {_norm(k): int(v) for k, v in (attack._skills_sheet(agent).get("skills") or {}).items()}
    missing = [f"{name} {level}" for name, level in needed.items() if have.get(name, 0) < level]
    if not missing:
        return None
    return f"You don't know how to use {item.get('name') or 'that'} (needs {', '.join(missing)})."


def cost_of(params: dict[str, Any]) -> tuple[str, int]:
    name = str(params.get("cost_resource") or "").strip()
    try:
        amount = int(str(params.get("cost_amount") or "0").strip() or 0)
    except ValueError:
        amount = 0
    return (name, amount) if name and amount > 0 else ("", 0)


def cost_problem(agent, params: dict[str, Any]) -> str | None:
    name, amount = cost_of(params)
    if not name:
        return None
    res_sheet = sys.modules.get("studio_plugin_rpg.resources.sheet")
    pool = res_sheet.get_resource(agent, name) if res_sheet is not None else None
    if pool is None:
        return f"You have no {name} to spend (needs {amount})."
    if int(pool["current"]) < amount:
        return f"Not enough {name}: needs {amount}, you have {pool['current']}."
    return None


def pay_cost(session, agent, params: dict[str, Any]) -> str:
    """Spend the cost; returns ' (3 mana spent, 4 left)' or ''."""
    name, amount = cost_of(params)
    if not name:
        return ""
    res_sheet = sys.modules["studio_plugin_rpg.resources.sheet"]
    change, err = res_sheet.adjust_resource(session, agent, name, -amount)
    if err or change is None:
        return ""
    thresholds = sys.modules.get("studio_plugin_rpg.resources.thresholds")
    if thresholds is not None:
        thresholds.apply_after_adjust(session, agent, change)
    left = (res_sheet.get_resource(agent, name) or {}).get("current")
    return f" ({amount} {name} spent, {left} left)"


def validate_params(params: dict[str, str]) -> str | None:
    rolled = dice.parse_damage(str(params.get("heal") or ""))
    if isinstance(rolled, str):
        return f"Heals: {rolled}"
    if str(params.get("who") or "anyone") not in WHO:
        return "who must be anyone, self or others."
    for key in ("cost_amount", "area_radius"):
        raw = str(params.get(key) or "").strip()
        if raw and not raw.isdigit():
            return f"{key} must be a whole number."
    return None


def _radius(params: dict[str, Any]) -> int:
    raw = str(params.get("area_radius") or "0").strip()
    return int(raw) if raw.isdigit() else 0


def _hurt(agent) -> bool:
    block = sheet.get_hp_block(agent)
    hp, max_hp = block.get("hp"), block.get("max_hp")
    return not (hp is not None and max_hp is not None and int(hp) >= int(max_hp))


def recipients(session, agent, center, params) -> list:
    """Who an (area) heal aimed at *center* reaches: hurt, alive, friendly."""
    radius = _radius(params)
    if radius <= 0:
        return [center]
    teams = sys.modules.get("studio_plugin_rpg.combat.teams")
    area = session.get_area_for_agent(center)
    out = []
    for other in list(getattr(area, "agents", None) or []):
        if chebyshev_distance(other.position, center.position) > radius:
            continue
        if sheet.is_dead(other) or not _hurt(other):
            continue
        if other.id != agent.id and teams is not None:
            if teams.relation(session, agent.id, other.id) in ("enemy", "truce"):
                continue
        out.append(other)
    return out


def heal_stub(session, area, agent, obj, action) -> str | None:
    del session, area, agent, obj, action
    return 'Use it as a turn verb: "verb": "<action name>", "target": "<agent id>".'


# --- item actions -----------------------------------------------------------------


def heal_actions(session, agent) -> list[tuple[str, dict, Any]]:
    """(verb, item, action) for this agent's carried combat_heal actions."""
    inv = sys.modules.get("studio_plugin_rpg.inventory.state")
    serialization = sys.modules.get("studio_plugin_rpg.inventory.serialization")
    if session is None or inv is None or serialization is None:
        return []
    out = []
    for item in inv.agent_items(session, agent.id):
        for name, action in serialization.deserialize_actions(item.get("actions")).items():
            if getattr(action, "handler_id", None) == HANDLER_ID:
                out.append((str(name), item, action))
    return out


def _reach(action) -> int:
    try:
        return max(0, int(action.range if action.range is not None else 1))
    except (TypeError, ValueError):
        return 1


def why_cannot_heal(session, agent, item, action, target) -> str | None:
    params = dict(action.handler_params or {})
    skill = requirement_problem(agent, item, params)
    if skill:
        return skill
    who = str(params.get("who") or "anyone")
    if target is None:
        return "No such target."
    if who == "self" and target.id != agent.id:
        return f"{item.get('name')} can only heal yourself."
    if who == "others" and target.id == agent.id:
        return f"{item.get('name')} cannot heal yourself."
    if sheet.is_dead(target):
        return f"{target.name} is dead; healing cannot help."
    if session.get_area_for_agent(target) is not session.get_area_for_agent(agent):
        return f"{target.name} is not here."
    if target.id != agent.id and chebyshev_distance(agent.position, target.position) > _reach(
        action
    ):
        return f"{target.name} is too far away (range {_reach(action)})."
    if _radius(params) <= 0 and not _hurt(target):
        return f"{target.name} is not hurt."
    if _radius(params) > 0 and not recipients(session, agent, target, params):
        return f"Nobody around {target.name} needs healing."
    return cost_problem(agent, params)


def targets_for(session, agent, item, action) -> list:
    area = session.get_area_for_agent(agent)
    if area is None:
        return []
    return [o for o in area.agents if why_cannot_heal(session, agent, item, action, o) is None]


def _make_executor(verb: str):
    def executor(session, agent, area, turn):
        del area
        options = [(i, a) for v, i, a in heal_actions(session, agent) if v == verb]
        if not options:
            return f"You are not carrying anything you can {verb}."
        raw = (turn.target or "").strip()
        item_ids = {str(i.get("item_id")) for i, _a in options}
        target = agent if (not raw or raw in item_ids) else session.get_agent(raw)
        problem = None
        for item, action in options:
            problem = why_cannot_heal(session, agent, item, action, target)
            if problem is None:
                break
        if problem:
            return problem
        return _heal(session, agent, item, action, target)

    return executor


def _heal_one(session, target, amount: int) -> tuple[int, int, int, bool]:
    """Heal *target* by *amount*: (gained, after, max_hp, got_up)."""
    sheet.ensure_default_hp(session, target)
    block = sheet.get_hp_block(target)
    before = int(block.get("hp") or 0)
    max_hp = int(block.get("max_hp") or before)
    after = min(max_hp, max(0, before) + amount)
    sheet.write_hp(session, target, hp=after, max_hp=max_hp)
    got_up = before <= 0 < after
    if got_up:
        _call_off_executions(session, target)
        _rejoin_turn_order(session, target)
        attack.queue_area_event(session, f"[Healing] {target.name} is back on their feet.")
    return after - max(0, before), after, max_hp, got_up


def _rejoin_turn_order(session, target) -> None:
    """Going down removed them from the turn order; back up = back in, at the end."""
    if not state.combat_active(session):
        return
    teams = sys.modules.get("studio_plugin_rpg.combat.teams")
    if teams is not None and teams.fight_teams(session) and not teams.team_of(session, target.id):
        return  # was never part of this fight
    from backend.initiative import get_initiative_state, put_initiative

    init = get_initiative_state(session)
    order = list(init.get("order") or [])
    if target.id in order:
        return
    put_initiative(session, order=[*order, target.id], index=int(init.get("index") or 0))


def _heal(session, agent, item, action, target) -> ActionOutcome | str:
    params = dict(action.handler_params or {})
    rolled = dice.roll_damage(str(params.get("heal") or "1"))
    if isinstance(rolled, str):
        return rolled
    healed = recipients(session, agent, target, params)
    spent = pay_cost(session, agent, params)
    item_name = str(item.get("name") or "item")
    if str(params.get("use_up") or "no") == "yes":
        inv = sys.modules["studio_plugin_rpg.inventory.state"]
        items, index = inv.find_item(session, agent.id, str(item.get("item_id")))
        if index is not None:
            inv.set_agent_items(session, agent.id, items[:index] + items[index + 1 :])
    parts, passive_parts = [], []
    for who in healed:
        gained, after, max_hp, got_up = _heal_one(session, who, int(rolled["total"]))
        name = "yourself" if who.id == agent.id else who.name
        up = f" {who.name} gets back up!" if got_up else ""
        parts.append(f"{name} +{gained} HP, now {after}/{max_hp}.{up}")
        them = "themself" if who.id == agent.id else who.name
        passive_parts.append(f"{them} +{gained} HP.{up}")
    radius = _radius(params)
    where = f" around {target.name} ({radius} tiles)" if radius > 0 else ""
    result = f"You heal with {item_name}{where} ({rolled['detail']}): " + " ".join(parts) + spent
    passive = f"{agent.name} heals with {item_name}{where}: " + " ".join(passive_parts)
    return ActionOutcome(result=result, passive_result=passive)


def _call_off_executions(session, target) -> None:
    execution = sys.modules.get("studio_plugin_rpg.combat.execution")
    if execution is None:
        return
    for executor_id in execution.executions_on(session, target.id):
        execution.cancel(session, executor_id)
        executor = session.get_agent(executor_id)
        if executor is not None:
            attack.queue_area_event(
                session,
                f"[Execution] {executor.name}'s execution of {target.name} is stopped: "
                f"{target.name} was healed.",
            )


# --- verbs, menus, prompt -----------------------------------------------------------


def ensure_verbs_for_items(items) -> None:
    serialization = sys.modules.get("studio_plugin_rpg.inventory.serialization")
    if serialization is None:
        return
    for item in items or []:
        if not isinstance(item, dict):
            continue
        for name, action in serialization.deserialize_actions(item.get("actions")).items():
            if getattr(action, "handler_id", None) == HANDLER_ID:
                _ensure_verb(str(name))


def _ensure_verb(verb: str) -> None:
    if _CTX is None or not verb or verb in _REGISTERED:
        return
    _REGISTERED.add(verb)
    _CTX.register_turn_verb(
        verb,
        _make_executor(verb),
        description=f"Heal with a carried item ({verb}); target = agent id (yourself or ally)",
        path_target_from_turn=_path_target,
        path_range_from_turn=_path_range(verb),
    )


def _path_target(turn):
    raw = (turn.target or "").strip()
    return raw if raw.startswith("agent_") else None


def _path_range(verb: str):
    def fn(session, agent, area, turn):
        del area, turn
        conditions = sys.modules.get("studio_plugin_rpg.conditions")
        if conditions is not None and conditions.is_rooted(agent):
            return -1
        reaches = [_reach(a) for v, _i, a in heal_actions(session, agent) if v == verb]
        return max(reaches) if reaches else 1

    return fn


def ensure_all_verbs(session) -> None:
    inv = sys.modules.get("studio_plugin_rpg.inventory.state")
    if inv is None:
        return
    for items in (inv.ensure_inventory_state(session).get("by_agent") or {}).values():
        ensure_verbs_for_items(items)


def assist_rows(session, agent) -> list[dict[str, Any]]:
    """Join client rows: 'Drink Healing potion' on yourself, 'Cure wounds Bran' on others."""
    rows = []
    for verb, item, action in heal_actions(session, agent):
        if requirement_problem(agent, item, dict(action.handler_params or {})):
            continue  # not offered to someone who cannot use it
        for target in targets_for(session, agent, item, action):
            label = f"{verb.replace('_', ' ').capitalize()} ({item.get('name')})"
            if target.id != agent.id:
                label = f"{label} on {target.name}"
            rows.append({"id": target.id, "label": label, "verbs": [verb]})
    return rows


def prompt_lines(session, agent) -> list[str]:
    lines = []
    for verb, item, action in heal_actions(session, agent):
        params = dict(action.handler_params or {})
        if requirement_problem(agent, item, params):
            continue  # the AI is not told about items it cannot use
        name, amount = cost_of(params)
        cost = f", costs {amount} {name}" if name else ""
        used = ", used up" if str(params.get("use_up") or "no") == "yes" else ""
        who = str(params.get("who") or "anyone")
        aim = (
            "yourself"
            if who == "self"
            else f"an agent within {_reach(action)} tiles"
            + (" or yourself" if who == "anyone" else "")
        )
        lines.append(
            f'- Heal: {item.get("name")}: "action": "verb", "verb": "{verb}", '
            f'"target": "<agent id>" (heals {params.get("heal")} on {aim}{cost}{used}; '
            "gets a downed ally back up)."
        )
    return lines


def register(ctx) -> None:
    global _CTX
    _CTX = ctx
    _REGISTERED.clear()
    ctx.register_handler(
        HANDLER_ID,
        heal_stub,
        description="Carried item that heals HP (potion, healing spell on a spellbook)",
        validate_params=validate_params,
        param_fields=PARAM_FIELDS,
        summary_template="heal {heal}",
    )

    def on_session_loaded(session, **payload):
        del payload
        ensure_all_verbs(session)

    ctx.on("session_loaded", on_session_loaded)
