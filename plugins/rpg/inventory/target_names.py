"""Carried items may be named instead of given by id (Dave, Jan 1, 2027).

Registered with the engine's ``register_target_resolver``: after area names are
tried, a verb target naming a carried item ("Glass of Red Wine") becomes its
item id, and a give/show target "<person> <item>" with names ("Holt Glass of
Red Wine") becomes "<agent_id> <item_id>". The first match wins.
"""

from __future__ import annotations

from typing import Any

from . import state

AGENT_ITEM_VERBS = ("give", "show")


def _carried_item_id(session, agent_id: str, text: str) -> str | None:
    key = text.strip().lower()
    if not key:
        return None
    items = state.agent_items(session, agent_id)
    for item in items:
        if str(item.get("item_id", "")).lower() == key:
            return str(item["item_id"])
    for item in items:
        if str(item.get("name", "")).strip().lower() == key:
            return str(item["item_id"])
    return None


def _agent_id_here(area, text: str) -> str | None:
    key = text.strip().lower()
    for agent in area.agents:
        if agent.id.lower() == key:
            return agent.id
    for agent in area.agents:
        if agent.name.strip().lower() == key:
            return agent.id
    return None


def resolve_inventory_target(session, agent, area, turn) -> Any:
    """New target for *turn* (ids), or None when nothing here matches."""
    if not state.plugin_enabled(session) or turn.action != "verb":
        return None
    target = (turn.target or "").strip()
    if not target:
        return None
    if str(turn.verb or "").strip() in AGENT_ITEM_VERBS:
        words = target.split()
        for cut in range(1, len(words)):
            who = _agent_id_here(area, " ".join(words[:cut]))
            what = _carried_item_id(session, agent.id, " ".join(words[cut:]))
            if who and what:
                return f"{who} {what}"
        return None
    return _carried_item_id(session, agent.id, target)
