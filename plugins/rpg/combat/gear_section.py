"""Agent dialog → Game stats → Gear: pick a weapon and armor from templates.

Saving the dialog gives the agent the chosen items (or re-equips one it
already carries) and equips them, so a GM never has to visit the Plugins tab
to arm a goblin. Picking "(none)" unequips (the item stays in the bag).
"""

from __future__ import annotations

import sys
from typing import Any

state = sys.modules["studio_plugin_rpg.combat.state"]
sheet = sys.modules["studio_plugin_rpg.combat.sheet"]
equip = sys.modules["studio_plugin_rpg.combat.equip"]

SECTION_ID = "gear"
KEEP = "__keep__"
SLOTS = (("weapon", sheet.WEAPON_SLOT), ("armor", sheet.ARMOR_SLOT))


def _inv():
    return sys.modules.get("studio_plugin_rpg.inventory.state")


def _from_template():
    return sys.modules.get("studio_plugin_rpg.inventory.from_template")


def gear_templates() -> dict[str, list[tuple[str, str]]]:
    """{"weapon": [(template_id, name)], "armor": [...]} from the template library."""
    from backend.entity_templates_api import get_entity_template, list_entity_templates

    out: dict[str, list[tuple[str, str]]] = {"weapon": [], "armor": []}
    for meta in list_entity_templates().get("templates") or []:
        if meta.get("kind") != "object":
            continue
        loaded = get_entity_template(str(meta["id"]))
        template = loaded.get("template") if loaded.get("ok") else None
        combat = sheet.parse_item_combat(template) if isinstance(template, dict) else None
        if combat is None:
            continue
        slot = "weapon" if combat.get("slot") == sheet.WEAPON_SLOT else "armor"
        out[slot].append((str(meta["id"]), str(meta.get("name") or meta["id"])))
    for rows in out.values():
        rows.sort(key=lambda row: row[1].lower())
    return out


def _equipped_item(session, agent, slot: str) -> dict[str, Any] | None:
    getter = state.get_equipped_weapon_id if slot == "weapon" else state.get_equipped_armor_id
    item_id = getter(session, agent.id)
    inv = _inv()
    if not item_id or inv is None:
        return None
    items, index = inv.find_item(session, agent.id, item_id)
    return items[index] if index is not None else None


def build_gear_section(session, entity) -> dict[str, Any]:
    library = gear_templates()
    fields = []
    for slot, _sheet_slot in SLOTS:
        current = _equipped_item(session, entity, slot) if entity is not None else None
        options = [{"value": "", "label": "(none)"}]
        value = ""
        if current is not None:
            tid = str(current.get("template_id") or "")
            if tid and any(t == tid for t, _ in library[slot]):
                value = tid
            else:
                value = KEEP
                options.append({"value": KEEP, "label": f"(keep {current.get('name')})"})
        options.extend({"value": tid, "label": name} for tid, name in library[slot])
        fields.append(
            {
                "name": slot,
                "label": slot.capitalize(),
                "type": "select",
                "options": options,
                "value": value,
                "half": True,
            }
        )
    return {
        "title": "Gear",
        "hint": "Picked items are given and equipped when you save. Templates starting with rpg- come with Studio; save your own with right-click → Save as….",
        "fields": fields,
    }


def _equip(session, agent, item_id: str) -> str | None:
    result = equip.equip_item(session, agent, item_id)
    return result if isinstance(result, str) else None


def apply_gear(session, agent, values: dict[str, Any]) -> str | None:
    from backend.entity_templates_api import get_entity_template

    inv = _inv()
    make = _from_template()
    if inv is None or make is None:
        return None
    notes: list[str] = []
    for slot, _sheet_slot in SLOTS:
        wanted = str(values.get(slot) or "").strip()
        if wanted == KEEP:
            continue
        current = _equipped_item(session, agent, slot)
        if current is not None and str(current.get("template_id") or "") == wanted and wanted:
            continue
        if not wanted:
            if current is not None:
                equip.unequip_item(session, agent, slot)
                notes.append(f"Unequipped {current.get('name')}.")
            continue
        items = inv.agent_items(session, agent.id)
        carried = next((i for i in items if str(i.get("template_id") or "") == wanted), None)
        if carried is None:
            loaded = get_entity_template(wanted)
            if not loaded.get("ok"):
                notes.append(str(loaded.get("message")))
                continue
            try:
                carried = make.item_from_object_template(
                    session, agent, loaded["template"], template_id=wanted
                )
            except ValueError as exc:
                notes.append(str(exc))
                continue
            inv.set_agent_items(session, agent.id, [*items, carried])
        err = _equip(session, agent, str(carried["item_id"]))
        if err:
            notes.append(f"{carried.get('name')} is in the bag but not equipped: {err}")
        else:
            notes.append(f"Equipped {carried.get('name')}.")
    return " ".join(notes) or None
