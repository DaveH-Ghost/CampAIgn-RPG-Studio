"""Carry inventory and equipped gear inside saved agent templates."""

from __future__ import annotations

import copy
import sys
from typing import Any

from campaign_rpg_engine.area_edit import generate_object_id

state = sys.modules["studio_plugin_rpg.inventory.state"]
from_template = sys.modules["studio_plugin_rpg.inventory.from_template"]


def _combat_state():
    return sys.modules.get("studio_plugin_rpg.combat.state")


def export_agent_items(session, agent) -> dict[str, Any] | None:
    items = [i for i in state.agent_items(session, agent.id) if isinstance(i, dict)]
    if not items:
        return None
    data: dict[str, Any] = {"inventory": copy.deepcopy(items)}
    combat = _combat_state()
    if combat is not None:
        ids = [str(i.get("item_id") or "") for i in items]
        for slot, getter in (
            ("equipped_weapon", combat.get_equipped_weapon_id),
            ("equipped_armor", combat.get_equipped_armor_id),
        ):
            item_id = getter(session, agent.id)
            if item_id and item_id in ids:
                data[slot] = ids.index(item_id)
    return data


def apply_agent_items(session, agent, data: dict[str, Any]) -> str | None:
    raw = data.get("inventory") if isinstance(data, dict) else None
    if not isinstance(raw, list) or not raw:
        return None
    area = session.get_area_for_agent(agent)
    if area is None:
        return None
    reserved = set(from_template._all_reserved_item_ids(session))
    new_items: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        fresh = copy.deepcopy(item)
        fresh["item_id"] = generate_object_id(
            area, str(item.get("name") or "item"), reserved_ids=frozenset(reserved)
        )
        reserved.add(fresh["item_id"])
        new_items.append(fresh)
    if not new_items:
        return None
    existing = state.agent_items(session, agent.id)
    state.set_agent_items(session, agent.id, [*existing, *new_items])

    combat = _combat_state()
    equipped: list[str] = []
    if combat is not None:
        for slot, setter in (
            ("equipped_weapon", combat.set_equipped_weapon),
            ("equipped_armor", combat.set_equipped_armor),
        ):
            index = data.get(slot)
            if isinstance(index, int) and 0 <= index < len(new_items):
                setter(session, agent.id, new_items[index]["item_id"])
                equipped.append(str(new_items[index].get("name") or ""))
    names = ", ".join(str(i.get("name") or i["item_id"]) for i in new_items)
    note = f"Carrying: {names}."
    if equipped:
        note += f" Equipped: {', '.join(equipped)}."
    return note
