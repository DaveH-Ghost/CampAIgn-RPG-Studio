"""Inventory-specific interaction handlers."""

from __future__ import annotations

import sys

state = sys.modules["studio_plugin_rpg.inventory.state"]

_HANDLER_CONSUME = "inventory_consume"


def inventory_consume(session, area, agent, obj, action) -> str | None:
    """Remove a carried item (eat, drink, etc.). Fails if the object is still on the grid."""
    del area, action
    if session is None:
        return "inventory_consume requires a session."
    items, index = state.find_item(session, agent.id, obj.id)
    if index is None:
        return f"You must pick up {obj.name} before you can use it that way."
    remaining = items[:index] + items[index + 1 :]
    state.set_agent_items(session, agent.id, remaining)
    return None


REQUIRE_HANDLER_ID = "inventory_require"

REQUIRE_PARAM_FIELDS = [
    {
        "name": "item",
        "label": "Must be carrying (item name, e.g. Cage key)",
        "type": "text",
        "required": True,
        "placeholder": "Cage key",
    },
    {
        "name": "use_up",
        "label": "Use it up",
        "type": "select",
        "default": "no",
        "changes_when": "yes",  # the action dialog's step-order warning reads this
        "options": [
            {"value": "no", "label": "no (they keep it: a key ring)"},
            {"value": "yes", "label": "yes (it is gone: a one-time key, a ticket)"},
        ],
    },
    {
        "name": "fail_result",
        "label": "Refusal text (blank = You need the Cage key.)",
        "type": "textarea",
        "placeholder": "The lock is heavy iron. You'd need the key.",
    },
]

REQUIRE_SUMMARY = "inventory_require {item}"


def _norm(name) -> str:
    return " ".join(str(name or "").lower().split())


def carried_index(session, agent_id: str, item_name: str) -> int | None:
    """Index of the first carried item called *item_name* (capitals ignored)."""
    wanted = _norm(item_name)
    for i, item in enumerate(state.agent_items(session, agent_id)):
        if _norm(item.get("name")) == wanted:
            return i
    return None


def validate_require_params(params: dict[str, str]) -> str | None:
    if not str(params.get("item") or "").strip():
        return "inventory_require needs an item name, e.g. Cage key."
    return None


def inventory_require(session, area, agent, obj, action) -> str | None:
    """Stop here unless the actor carries the item; optionally use it up."""
    del area, obj
    if session is None or not state.plugin_enabled(session):
        return "RPG plugin is not enabled."
    params = dict(action.handler_params or {})
    err = validate_require_params(params)
    if err:
        return err
    name = str(params["item"]).strip()
    index = carried_index(session, agent.id, name)
    if index is None:
        custom = str(params.get("fail_result") or "").strip()
        return custom or f"You need the {name}."
    if str(params.get("use_up") or "").strip().lower() == "yes":
        items = state.agent_items(session, agent.id)
        state.set_agent_items(session, agent.id, items[:index] + items[index + 1 :])
    return None


__all__ = [
    "_HANDLER_CONSUME",
    "REQUIRE_HANDLER_ID",
    "carried_index",
    "inventory_consume",
    "inventory_require",
]
