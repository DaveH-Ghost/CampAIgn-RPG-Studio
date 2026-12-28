"""Damage spells and area effects: ``combat_spell`` actions on carried items.

A wand, spellbook, holy symbol or alchemist's bomb carries an action with
handler ``combat_spell``; it becomes a turn verb named after the action
(``fireball``, ``throw``). It does not need to be equipped. Combat only.

Params:
- ``damage`` (dice), ``stat`` (caster ability for the attack roll)
- ``area_radius``: 0 = just the target; N = everyone within N tiles of the target
- ``hits_allies``: ``yes`` = everyone in the area, you and your team included
- ``save_ability`` + ``save_dc``: each target rolls d20 + ability vs DC; success
  = half damage. Blank = an attack roll (d20 + stat vs AC) per target.
- ``on_hit_root`` / ``on_hit_stun``: like weapons (turns; 0 = until freed)
- ``cost_resource`` + ``cost_amount``, ``use_up``: like healing
Range = the action's range (distance to the target / centre).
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
equip = sys.modules["studio_plugin_rpg.combat.equip"]
healing = sys.modules["studio_plugin_rpg.combat.healing"]

HANDLER_ID = "combat_spell"
ABILITIES = ("STR", "DEX", "CON", "INT", "WIS", "CHA")
_CTX = None
_REGISTERED: set[str] = set()

_ABILITY_OPTIONS = [{"value": a, "label": a} for a in ABILITIES]

PARAM_FIELDS = [
    {
        "name": "damage",
        "label": "Damage (dice)",
        "type": "text",
        "required": True,
        "default": "3d6",
    },
    {
        "name": "stat",
        "label": "Caster ability (attack roll)",
        "type": "select",
        "options": _ABILITY_OPTIONS,
        "default": "INT",
    },
    {
        "name": "area_radius",
        "label": "Area radius in tiles (0 = single target)",
        "type": "number",
        "default": "0",
        "min": 0,
    },
    {
        "name": "hits_allies",
        "label": "Area also hits allies (and you)",
        "type": "select",
        "options": [{"value": "no", "label": "No, enemies only"}, {"value": "yes", "label": "Yes"}],
        "default": "no",
    },
    {
        "name": "save_ability",
        "label": "Saving throw for half damage (blank = attack roll vs AC)",
        "type": "select",
        "options": [{"value": "", "label": "None (attack roll)"}, *_ABILITY_OPTIONS],
        "default": "",
    },
    {"name": "save_dc", "label": "Save DC", "type": "number", "default": "13", "min": 1},
    {
        "name": "on_hit_root",
        "label": "On hit: root for N turns (blank = no, 0 = until freed)",
        "type": "number",
    },
    {
        "name": "on_hit_stun",
        "label": "On hit: stun for N turns (blank = no, 0 = until freed)",
        "type": "number",
    },
    sys.modules["studio_plugin_rpg.combat.requirements"].field("arcane magic 1"),
    *[f for f in healing.PARAM_FIELDS if f["name"] in ("cost_resource", "cost_amount", "use_up")],
]


def _int(raw: Any, default: int = 0) -> int:
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return default


def validate_params(params: dict[str, str]) -> str | None:
    if isinstance(dice.parse_damage(str(params.get("damage") or "")), str):
        return "Damage must be dice like 3d6 or 2d8+2."
    if str(params.get("stat") or "INT") not in ABILITIES:
        return "Caster ability must be STR, DEX, CON, INT, WIS or CHA."
    save = str(params.get("save_ability") or "")
    if save and save not in ABILITIES:
        return "Saving throw must be blank or an ability."
    for key in ("area_radius", "save_dc", "cost_amount", "on_hit_root", "on_hit_stun"):
        raw = str(params.get(key) or "").strip()
        if raw and not raw.isdigit():
            return f"{key} must be a whole number."
    return None


def spell_stub(session, area, agent, obj, action) -> str | None:
    del session, area, agent, obj, action
    return 'In combat, use it as a turn verb: "verb": "<action name>", "target": "<agent id>".'


# --- lookup -----------------------------------------------------------------------


def spell_actions(session, agent) -> list[tuple[str, dict, Any]]:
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
    return max(0, _int(action.range if action.range is not None else 1, 1))


def caught_in_area(session, agent, center, params) -> list:
    """Everyone the spell hits when aimed at *center*."""
    radius = _int(params.get("area_radius"), 0)
    if radius <= 0:
        return [center]
    hits_allies = str(params.get("hits_allies") or "no") == "yes"
    teams = sys.modules.get("studio_plugin_rpg.combat.teams")
    area = session.get_area_for_agent(center)
    out = []
    for other in list(getattr(area, "agents", None) or []):
        if chebyshev_distance(other.position, center.position) > radius:
            continue
        if attack.can_be_attacked(session, other) and other.id != agent.id:
            continue
        if other.id == agent.id and not (hits_allies and attack.in_fight(session, agent.id)):
            continue
        rel = teams.relation(session, agent.id, other.id) if teams is not None else ""
        if rel == "truce" or (rel == "ally" and not hits_allies):
            continue
        out.append(other)
    return out


def why_cannot_cast(session, agent, item, action, target) -> str | None:
    skill = healing.requirement_problem(agent, item, dict(action.handler_params or {}))
    if skill:
        return skill
    gate = attack.can_attack(session, agent.id)
    if gate:
        return gate
    if target is None:
        return "No such target."
    if session.get_area_for_agent(target) is not session.get_area_for_agent(agent):
        return f"{target.name} is not here."
    params = dict(action.handler_params or {})
    radius = _int(params.get("area_radius"), 0)
    if radius <= 0:
        if target.id == agent.id:
            return "You cannot target yourself."
        problem = attack.can_be_attacked(session, target) or attack.truce_problem(
            session, agent, target
        )
        if problem:
            return problem
    dist = chebyshev_distance(agent.position, target.position)
    if dist > _reach(action):
        return f"{target.name} is too far away (range {_reach(action)}, distance {dist})."
    if not caught_in_area(session, agent, target, params):
        return "Nobody you can hurt is in that area."
    return healing.cost_problem(agent, params)


def targets_for(session, agent, item, action) -> list:
    area = session.get_area_for_agent(agent)
    if area is None:
        return []
    teams = sys.modules.get("studio_plugin_rpg.combat.teams")
    out = []
    for other in area.agents:
        if other.id == agent.id:
            continue
        if teams is not None and teams.relation(session, agent.id, other.id) in ("ally", "truce"):
            continue
        if why_cannot_cast(session, agent, item, action, other) is None:
            out.append(other)
    return out


# --- casting ----------------------------------------------------------------------


def _cast(session, agent, item, action, center, spell: str) -> ActionOutcome | str:
    params = dict(action.handler_params or {})
    victims = caught_in_area(session, agent, center, params)
    rolled = dice.roll_damage(str(params.get("damage") or "1d6"))
    if isinstance(rolled, str):
        return rolled
    spent = healing.pay_cost(session, agent, params)
    caster_stats = attack._skills_sheet(agent).get("stats") or {}
    stat = str(params.get("stat") or "INT")
    mod = attack._stat_mod(caster_stats, stat)
    save = str(params.get("save_ability") or "")
    dc = _int(params.get("save_dc"), 13)
    handlers = sys.modules.get("studio_plugin_rpg.combat.handlers")
    conditions = sys.modules.get("studio_plugin_rpg.conditions")
    parts, passive_parts = [], []
    for victim in victims:
        sheet.ensure_default_hp(session, victim)
        if save:
            roll = dice.roll_d20()
            vmod = attack._stat_mod(attack._skills_sheet(victim).get("stats") or {}, save)
            saved = roll + vmod >= dc
            dmg = int(rolled["total"]) // 2 if saved else int(rolled["total"])
            how = f"{save} save {roll + vmod} vs DC {dc}: {'half' if saved else 'full'}"
            landed = not saved
        else:
            roll = dice.roll_d20()
            ac = equip.compute_ac(session, victim)
            landed = roll + mod >= ac
            dmg = int(rolled["total"]) if landed else 0
            how = f"d20={roll}{mod:+d} vs AC {ac}: {'hit' if landed else 'miss'}"
        if dmg <= 0:
            parts.append(f"{victim.name} unhurt ({how})")
            passive_parts.append(f"{victim.name} avoids it")
            continue
        new_hp, downed, killed = attack._apply_damage_and_maybe_down(session, agent, victim, dmg)
        fate = " and dies" if killed else " and is downed" if downed else f", HP {new_hp}"
        effect = ""
        if landed and not downed and handlers is not None and conditions is not None:
            applied = [
                conditions.describe(n, t)
                for n, t in handlers.on_hit_conditions(action)
                if conditions.apply_condition(session, victim, n, t) is None
            ]
            if applied:
                effect = f", {' and '.join(applied)}"
        parts.append(f"{victim.name} takes {dmg}{fate}{effect} ({how})")
        passive_parts.append(f"{victim.name} takes {dmg}{fate}")
    item_name = str(item.get("name") or "item")
    if str(params.get("use_up") or "no") == "yes":
        inv = sys.modules["studio_plugin_rpg.inventory.state"]
        items, index = inv.find_item(session, agent.id, str(item.get("item_id")))
        if index is not None:
            inv.set_agent_items(session, agent.id, items[:index] + items[index + 1 :])
    radius = _int(params.get("area_radius"), 0)
    where = f" around {center.name} ({radius} tiles)" if radius > 0 else f" at {center.name}"
    result = (
        f"You use {spell} ({item_name}){where}; damage {rolled['detail']}. "
        + "; ".join(parts)
        + f".{spent}"
    )
    passive = f"{agent.name} uses {spell}{where}: " + "; ".join(passive_parts) + "."
    return sys.modules["studio_plugin_rpg.combat.handlers"].with_flavor(
        action,
        ActionOutcome(result=result, passive_result=passive),
        actor=agent.name,
        target=center.name,
        item=item_name,
    )


def _make_executor(verb: str):
    def executor(session, agent, area, turn):
        del area
        options = [(i, a) for v, i, a in spell_actions(session, agent) if v == verb]
        if not options:
            return f"You are not carrying anything that can {verb}."
        target = session.get_agent((turn.target or "").strip())
        problem = None
        for item, action in options:
            problem = why_cannot_cast(session, agent, item, action, target)
            if problem is None:
                return _cast(session, agent, item, action, target, _label(verb))
        return problem

    return executor


# --- verbs, menus, prompt ---------------------------------------------------------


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
        description=f"Combat: use a carried spell or bomb ({verb}); target = agent id",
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
        reaches = [_reach(a) for v, _i, a in spell_actions(session, agent) if v == verb]
        return max(reaches) if reaches else 1

    return fn


def ensure_all_verbs(session) -> None:
    inv = sys.modules.get("studio_plugin_rpg.inventory.state")
    if inv is None:
        return
    for items in (inv.ensure_inventory_state(session).get("by_agent") or {}).values():
        ensure_verbs_for_items(items)


def _label(verb: str) -> str:
    return verb.replace("_", " ").capitalize()


def assist_rows(session, agent) -> list[dict[str, Any]]:
    rows = []
    for verb, item, action in spell_actions(session, agent):
        for target in targets_for(session, agent, item, action):
            rows.append(
                {
                    "id": target.id,
                    "label": f"{_label(verb)} ({item.get('name')}) at {target.name}",
                    "verbs": [verb],
                }
            )
    return rows


def describe(action) -> str:
    params = dict(action.handler_params or {})
    bits = [f"{params.get('damage')} damage", f"range {_reach(action)}"]
    radius = _int(params.get("area_radius"), 0)
    if radius > 0:
        if params.get("hits_allies") == "yes":
            bits.append(
                f"hits EVERYONE within {radius} tiles of the target, allies included; "
                f"you are hit too unless you are more than {radius} tiles from the target"
            )
        else:
            bits.append(f"hits enemies within {radius} tiles of the target")
    if params.get("save_ability"):
        bits.append(f"{params['save_ability']} save DC {_int(params.get('save_dc'), 13)} for half")
    name, amount = healing.cost_of(params)
    if name:
        bits.append(f"costs {amount} {name}")
    if params.get("use_up") == "yes":
        bits.append("used up")
    return ", ".join(bits)


def prompt_lines(session, agent) -> list[str]:
    lines = []
    for verb, item, action in spell_actions(session, agent):
        if healing.requirement_problem(agent, item, dict(action.handler_params or {})):
            continue  # the AI is not told about spells it cannot cast
        lines.append(
            f'- Spell: {item.get("name")}: "action": "verb", "verb": "{verb}", '
            f'"target": "<agent id>" ({describe(action)}; combat only).'
        )
    return lines


def register(ctx) -> None:
    global _CTX
    _CTX = ctx
    _REGISTERED.clear()
    ctx.register_handler(
        HANDLER_ID,
        spell_stub,
        description="Carried item that deals damage, optionally in an area (fireball, bomb)",
        validate_params=validate_params,
        param_fields=PARAM_FIELDS,
        summary_template="spell {damage} r{area_radius}",
    )

    def on_session_loaded(session, **payload):
        del payload
        ensure_all_verbs(session)

    ctx.on("session_loaded", on_session_loaded)
