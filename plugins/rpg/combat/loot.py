"""Search and loot: take gear off the downed, the dead and captives.

Rules (Dave, Dec 2026):
- Equipped weapons and armor are visible to everyone ("wielding Spear,
  wearing Leather armor"). Carried items are private.
- ``search`` (one action, next to them) shows the searcher everything the
  person carries. Only the searcher learns it.
- ``loot`` (one action, next to them) takes one item. You can always loot,
  but before a search you only know their equipped gear: take that by name,
  or grab something you can't see and get a random item.
- Who can be searched / looted: downed, dead, tied up (the rope's untie
  root) or stunned characters. Allies too (grab a fallen friend's potion).
  Not yourself, not someone only held by a trap (they can still fight), and
  not a team whose surrender was accepted (truce) while the fight lasts.

What each searcher has seen lives in the combat extension::

    {"searched": {"<searcher id>": ["<person id>", ...]}}
"""

from __future__ import annotations

import random
import sys
from typing import Any

from campaign_rpg_engine.action_outcome import ActionOutcome
from campaign_rpg_engine.grid import chebyshev_distance

common = sys.modules["studio_plugin_rpg.common"]
state = sys.modules["studio_plugin_rpg.combat.state"]
sheet = sys.modules["studio_plugin_rpg.combat.sheet"]

SEARCH_VERB = "search"
LOOT_VERB = "loot"
REACH = 1  # tiles (5 ft)
SOMETHING = "something"  # loot target for a blind grab


def _inv():
    return sys.modules.get("studio_plugin_rpg.inventory.state")


def _conditions():
    return sys.modules.get("studio_plugin_rpg.conditions")


def _teams():
    return sys.modules.get("studio_plugin_rpg.combat.teams")


# --- what everyone can see -------------------------------------------------------


def gear_text(session, agent) -> str:
    """'wielding Spear, wearing Leather armor' ('' when nothing is equipped)."""
    equip = sys.modules["studio_plugin_rpg.combat.equip"]
    bits = []
    weapon = equip.get_equipped_weapon(session, agent)
    armor = equip.get_equipped_armor(session, agent)
    if weapon:
        bits.append(f"wielding {weapon.get('name')}")
    if armor:
        bits.append(f"wearing {armor.get('name')}")
    return ", ".join(bits)


def _equipped_ids(session, agent_id: str) -> set[str]:
    return {
        str(x)
        for x in (
            state.get_equipped_weapon_id(session, agent_id),
            state.get_equipped_armor_id(session, agent_id),
        )
        if x
    }


def state_word(agent) -> str:
    """Why they can be searched: 'dead', 'downed', 'tied up', 'stunned' ('' = they can't)."""
    if sheet.is_dead(agent):
        return "dead"
    if sheet.is_downed(agent):
        return "downed"
    conditions = _conditions()
    if conditions is not None:
        rooted = conditions.get_condition(agent, conditions.ROOTED)
        if rooted is not None and rooted.get("untie"):
            return "tied up"
        if conditions.is_bound(agent):
            return "bound"
        if conditions.is_stunned(agent):
            return "stunned"
    return ""


# --- searched state ---------------------------------------------------------------


def _searched(session) -> dict[str, list[str]]:
    ext = state.ensure_combat_state(session)
    raw = ext.get("searched")
    if not isinstance(raw, dict):
        raw = {}
        ext["searched"] = raw
    return raw


def has_searched(session, searcher_id: str, person_id: str) -> bool:
    return person_id in (_searched(session).get(searcher_id) or [])


def _remember(session, searcher_id: str, person_id: str) -> None:
    seen = _searched(session).setdefault(searcher_id, [])
    if person_id not in seen:
        seen.append(person_id)


def forget_person(session, person_id: str) -> None:
    """They are back on their feet: what anyone saw on them is stale."""
    for seen in _searched(session).values():
        if person_id in seen:
            seen.remove(person_id)


# --- checks -----------------------------------------------------------------------


def _actor_problem(agent) -> str | None:
    if sheet.is_dead(agent) or sheet.is_downed(agent):
        return "You are in no state to do that."
    conditions = _conditions()
    if conditions is not None and conditions.is_stunned(agent):
        return "You are stunned."
    return None


def target_problem(session, agent, person, *, check_reach: bool = True) -> str | None:
    """None if *agent* may search or loot *person* right now, else why not."""
    if person is None:
        return "There is nobody by that id here."
    if person.id == agent.id:
        return "You cannot search yourself."
    actor = _actor_problem(agent)
    if actor:
        return actor
    if session.get_area_for_agent(person) is not session.get_area_for_agent(agent):
        return f"{person.name} is not here."
    if not state_word(person):
        return f"{person.name} is still on their feet; you can only search the downed, the dead or captives."
    teams = _teams()
    if teams is not None and state.combat_active(session):
        if teams.relation(session, agent.id, person.id) == "truce":
            team = teams.team_of(session, person.id)
            return f"The {team} surrendered; their gear is theirs to keep."
    if check_reach and chebyshev_distance(agent.position, person.position) > REACH:
        return f"{person.name} is too far away; you need to be next to them."
    return None


def _parse_loot_target(raw: str) -> tuple[str, str]:
    parts = (raw or "").split()
    if not parts:
        return "", ""
    return parts[0], (parts[1] if len(parts) > 1 else SOMETHING)


def validate_search_turn(turn) -> str | None:
    if not (turn.target or "").strip():
        return "ERR:INVALID_TARGET: search needs target '<agent_id>'."
    return None


def validate_loot_turn(turn) -> str | None:
    if not _parse_loot_target(turn.target or "")[0]:
        return "ERR:INVALID_TARGET: loot needs target '<agent_id> <item_id>' (or '<agent_id> something')."
    return None


def _person_from_turn(turn) -> str | None:
    return _parse_loot_target(turn.target or "")[0] or None


def _range_unless_rooted(session, agent, area, turn) -> int:
    del session, area, turn
    conditions = _conditions()
    if conditions is not None and conditions.is_rooted(agent):
        return -1
    return REACH


# --- verbs ------------------------------------------------------------------------


def _items(session, person) -> list[dict[str, Any]]:
    inv = _inv()
    return list(inv.agent_items(session, person.id)) if inv is not None else []


def _item_label(session, person, item) -> str:
    name = str(item.get("name") or item.get("item_id"))
    if str(item.get("item_id")) in _equipped_ids(session, person.id):
        return f"{name} (equipped)"
    return name


def search(session, agent, area, turn) -> ActionOutcome | str:
    del area
    person = session.get_agent((turn.target or "").strip())
    why = target_problem(session, agent, person)
    if why:
        return why
    _remember(session, agent.id, person.id)
    items = _items(session, person)
    if items:
        found = ", ".join(f"{_item_label(session, person, i)} ({i.get('item_id')})" for i in items)
        result = f"You search {person.name} and find: {found}."
    else:
        result = f"You search {person.name}; they carry nothing."
    return ActionOutcome(result=result, passive_result=f"{agent.name} searches {person.name}.")


def loot(session, agent, area, turn) -> ActionOutcome | str:
    del area
    person_id, want = _parse_loot_target(turn.target or "")
    person = session.get_agent(person_id)
    why = target_problem(session, agent, person)
    if why:
        return why
    inv = _inv()
    if inv is None:
        return "Inventory is not available."
    items = _items(session, person)
    if not items:
        return f"{person.name} has nothing on them."
    visible = _equipped_ids(session, person.id)
    searched = has_searched(session, agent.id, person.id)
    chosen = next((i for i in items if str(i.get("item_id")) == want), None)
    blind = chosen is None or (not searched and str(chosen.get("item_id")) not in visible)
    if blind:
        if want not in (SOMETHING, "") and searched:
            return f"{person.name} is not carrying {want!r}."
        chosen = random.choice(items)  # you can't see it: grab whatever comes to hand
    item_id = str(chosen.get("item_id"))
    name = str(chosen.get("name") or item_id)
    if any(str(i.get("item_id")) == item_id for i in inv.agent_items(session, agent.id)):
        return f"You are already carrying {name}."

    # Off them (unequip if worn), onto you.
    if state.get_equipped_weapon_id(session, person.id) == item_id:
        state.set_equipped_weapon(session, person.id, None)
    if state.get_equipped_armor_id(session, person.id) == item_id:
        state.set_equipped_armor(session, person.id, None)
    inv.set_agent_items(session, person.id, [i for i in items if str(i.get("item_id")) != item_id])
    mine = list(inv.agent_items(session, agent.id))
    mine.append(dict(chosen))
    inv.set_agent_items(session, agent.id, mine)

    if blind:
        result = (
            f"You rummage through {person.name}'s things and come away with {name} ({item_id})."
        )
    else:
        result = f"You take {name} ({item_id}) from {person.name}."
    return common.fact_outcome(
        result,
        f"{agent.name} takes {name} from {person.name}.",
        about=(agent.id, person.id),
    )


# --- AI prompt and player menus -----------------------------------------------------


def _people_here(session, agent):
    area = session.get_area_for_agent(agent)
    return [a for a in (getattr(area, "agents", None) or []) if a.id != agent.id]


def prompt_lines(session, agent) -> list[str]:
    """People around you: their visible gear, and what you found when you searched them."""
    lines = []
    usable = False
    for other in _people_here(session, agent):
        word = state_word(other)
        if not word:
            forget_person(session, other.id)
        gear = gear_text(session, other)
        parts = [gear] if gear else []
        if word and target_problem(session, agent, other, check_reach=False) is None:
            usable = True
            if has_searched(session, agent.id, other.id):
                items = _items(session, other)
                found = (
                    ", ".join(
                        f"{_item_label(session, other, i)} ({i.get('item_id')})" for i in items
                    )
                    or "nothing"
                )
                parts.append(f"{word}; you searched them: {found}")
            else:
                parts.append(f"{word}; not searched yet")
        if parts:
            lines.append(f"- {other.name} ({other.id}): {'; '.join(parts)}")
    if not lines:
        return []
    out = ["", "People around you (gear they have equipped is visible to all):", *lines]
    if usable:
        out.append(
            f'Search someone downed, dead, tied up, bound or stunned (next to them): "action": "verb", '
            f'"verb": "{SEARCH_VERB}", "target": "<agent_id>". '
            f'Take one item: "verb": "{LOOT_VERB}", "target": "<agent_id> <item_id>" '
            f'(before a search you can take their equipped gear, or "<agent_id> {SOMETHING}" '
            "for a random item)."
        )
    return out


def assist_rows(session, agent) -> list[dict[str, Any]]:
    """Right-click someone lootable: Search, then Loot rows per known item."""
    if _actor_problem(agent):
        return []
    rows = []
    for other in _people_here(session, agent):
        if not state_word(other) or target_problem(session, agent, other, check_reach=False):
            continue
        rows.append(
            {
                "id": other.id,
                "target": other.id,  # own menu entry, not merged with Untie / Attack
                "label": f"Search {other.name}",
                "verbs": [SEARCH_VERB],
            }
        )
        known = has_searched(session, agent.id, other.id)
        visible = _equipped_ids(session, other.id)
        for item in _items(session, other):
            item_id = str(item.get("item_id"))
            if known or item_id in visible:
                rows.append(
                    {
                        "id": other.id,
                        "target": f"{other.id} {item_id}",
                        "label": f"Loot {_item_label(session, other, item)}",
                        "verbs": [LOOT_VERB],
                    }
                )
        if not known and _items(session, other):
            rows.append(
                {
                    "id": other.id,
                    "target": f"{other.id} {SOMETHING}",
                    "label": "Loot something (unsearched)",
                    "verbs": [LOOT_VERB],
                }
            )
    return rows


def register(ctx) -> None:
    ctx.register_turn_verb(
        SEARCH_VERB,
        search,
        description="Search a downed, dead, tied-up or stunned character next to you (target = agent id)",
        validate_turn=validate_search_turn,
        path_target_from_turn=_person_from_turn,
        path_range_from_turn=_range_unless_rooted,
    )
    ctx.register_turn_verb(
        LOOT_VERB,
        loot,
        description="Take one item from a downed, dead, tied-up or stunned character (target = agent_id item_id)",
        validate_turn=validate_loot_turn,
        path_target_from_turn=_person_from_turn,
        path_range_from_turn=_range_unless_rooted,
    )
