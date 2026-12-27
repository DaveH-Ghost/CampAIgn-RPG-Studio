"""Inventory extension state helpers (RPG plugin domain)."""

from __future__ import annotations

import sys
from typing import Any

RPG_PLUGIN_ID = "rpg"
EXT_KEY = "inventory"
_STUDIO_PLUGINS_KEY = "_studio_plugins"


def plugin_enabled(session) -> bool:
    raw = session.extensions.get(_STUDIO_PLUGINS_KEY) or {}
    enabled = raw.get("enabled") or []
    return RPG_PLUGIN_ID in enabled


def ensure_inventory_state(session) -> dict[str, Any]:
    ext = session.get_extension(EXT_KEY)
    if not isinstance(ext, dict):
        ext = {"by_agent": {}}
        session.set_extension(EXT_KEY, ext)
    by_agent = ext.get("by_agent")
    if not isinstance(by_agent, dict):
        by_agent = {}
        ext["by_agent"] = by_agent
    return ext


def agent_items(session, agent_id: str) -> list[dict[str, Any]]:
    ext = ensure_inventory_state(session)
    by_agent = ext.get("by_agent", {})
    items = by_agent.get(agent_id, [])
    return list(items) if isinstance(items, list) else []


def set_agent_items(session, agent_id: str, items: list[dict[str, Any]]) -> None:
    ext = ensure_inventory_state(session)
    ext["by_agent"][agent_id] = items
    combat_equip = sys.modules.get("studio_plugin_rpg.combat.equip")
    if combat_equip is not None:
        combat_equip.clear_stale_equipment(session, agent_id)
    conditions = sys.modules.get("studio_plugin_rpg.conditions")
    if conditions is not None:
        conditions.ensure_item_verbs_for_items(items)
    healing = sys.modules.get("studio_plugin_rpg.combat.healing")
    if healing is not None:
        healing.ensure_verbs_for_items(items)
    spells = sys.modules.get("studio_plugin_rpg.combat.spells")
    if spells is not None:
        spells.ensure_verbs_for_items(items)


def forget_agent(session, agent=None, **payload) -> None:
    """Drop a character's carried items and equipped slots.

    Runs when a character is removed, and when one is created (a new
    character starts empty-handed). Ids are reused, so without this a new
    "Goblin 2" would inherit the deleted one's spear.
    """
    del payload
    agent_id = str(getattr(agent, "id", "") or "").strip()
    if not agent_id:
        return
    for key in (EXT_KEY, "combat"):
        ext = session.get_extension(key)
        by_agent = ext.get("by_agent") if isinstance(ext, dict) else None
        if isinstance(by_agent, dict):
            by_agent.pop(agent_id, None)


def find_item(session, agent_id: str, item_id: str) -> tuple[list[dict[str, Any]], int | None]:
    items = agent_items(session, agent_id)
    for index, item in enumerate(items):
        if item.get("item_id") == item_id:
            return items, index
    return items, None
