"""Object create/edit form section for combat weapon/armor private_data."""

from __future__ import annotations

import sys
from typing import Any

state = sys.modules["studio_plugin_rpg.combat.state"]
sheet = sys.modules["studio_plugin_rpg.combat.sheet"]
common = sys.modules["studio_plugin_rpg.common"]

SECTION_ID = "equipment"
STAT_OPTIONS = [{"value": name, "label": name} for name in common.STAT_NAMES]


def _req_str(req: dict[str, int] | None) -> str:
    if not req:
        return ""
    parts = [f"{k}:{v}" for k, v in sorted(req.items())]
    return ", ".join(parts)


def _parse_req(raw: Any) -> dict[str, int]:
    text = str(raw or "").strip()
    if not text:
        return {}
    out: dict[str, int] = {}
    for part in text.replace(";", ",").split(","):
        piece = part.strip()
        if not piece:
            continue
        if ":" in piece:
            name, value = piece.split(":", 1)
        elif "=" in piece:
            name, value = piece.split("=", 1)
        else:
            continue
        key = common.canonical_stat_name(name)
        if not key:
            continue
        try:
            out[key] = int(value.strip())
        except (TypeError, ValueError):
            continue
    return out


def _current_block(entity) -> dict[str, Any] | None:
    if entity is None:
        return None
    item = {
        "private_data": getattr(entity, "private_data", "") or "",
    }
    return sheet.parse_item_combat(item)


def build_equipment_section(session, entity) -> dict[str, Any]:
    del session
    block = _current_block(entity)
    kind = "none"
    if block and block.get("slot") == sheet.WEAPON_SLOT:
        kind = "weapon"
    elif block and block.get("slot") == sheet.ARMOR_SLOT:
        kind = "armor"

    weapon = block if kind == "weapon" else {}
    armor = block if kind == "armor" else {}

    fields: list[dict[str, Any]] = [
        {
            "name": "kind",
            "label": "Combat role",
            "type": "select",
            "value": kind,
            "options": [
                {"value": "none", "label": "None (not equipment)"},
                {"value": "weapon", "label": "Weapon"},
                {"value": "armor", "label": "Armor"},
            ],
        },
        {
            "name": "range",
            "label": "Range (tiles)",
            "type": "number",
            "value": str(weapon.get("range", 1)),
            "showWhen": {"field": "kind", "values": ["weapon"]},
        },
        {
            "name": "attack_stat",
            "label": "Attack stat",
            "type": "select",
            "value": str(weapon.get("attack_stat") or "STR"),
            "options": STAT_OPTIONS,
            "showWhen": {"field": "kind", "values": ["weapon"]},
        },
        {
            "name": "accuracy_bonus",
            "label": "Accuracy bonus",
            "type": "number",
            "value": str(weapon.get("accuracy_bonus", 0)),
            "showWhen": {"field": "kind", "values": ["weapon"]},
        },
        {
            "name": "damage",
            "label": "Damage (NdM+mod)",
            "type": "text",
            "value": str(weapon.get("damage") or "1d8"),
            "showWhen": {"field": "kind", "values": ["weapon"]},
        },
        {
            "name": "tags",
            "label": "Weapon tags (e.g. crude, simple, blade)",
            "type": "text",
            "value": ", ".join(weapon.get("tags") or []) if isinstance(weapon, dict) else "",
            "showWhen": {"field": "kind", "values": ["weapon"]},
            "hint": (
                "A character with a skill of the same name (crude, or crude weapons) "
                "adds that skill to attack rolls with this weapon."
            ),
        },
        {
            "name": "weapon_req",
            "label": "Stat requirements (e.g. STR:12, DEX:10)",
            "type": "text",
            "value": _req_str(weapon.get("req") if isinstance(weapon, dict) else None),
            "showWhen": {"field": "kind", "values": ["weapon"]},
        },
        {
            "name": "base_ac",
            "label": "Base AC",
            "type": "number",
            "value": str(armor.get("base_ac", 14)),
            "showWhen": {"field": "kind", "values": ["armor"]},
        },
        {
            "name": "ac_stat",
            "label": "AC bonus stat (optional)",
            "type": "select",
            "value": str(armor.get("ac_stat") or ""),
            "options": [{"value": "", "label": "(none)"}] + STAT_OPTIONS,
            "showWhen": {"field": "kind", "values": ["armor"]},
        },
        {
            "name": "ac_stat_cap",
            "label": "AC stat bonus cap (optional)",
            "type": "number",
            "value": ("" if armor.get("ac_stat_cap") is None else str(armor.get("ac_stat_cap"))),
            "showWhen": {"field": "kind", "values": ["armor"]},
        },
        {
            "name": "armor_req",
            "label": "Stat requirements (e.g. STR:10)",
            "type": "text",
            "value": _req_str(armor.get("req") if isinstance(armor, dict) else None),
            "showWhen": {"field": "kind", "values": ["armor"]},
        },
    ]
    return {
        "title": "Combat — weapon / armor",
        "fields": fields,
    }


def apply_equipment_values(
    existing: dict[str, Any] | None,
    values: dict[str, Any],
) -> dict[str, Any] | None:
    del existing
    kind = str(values.get("kind") or "none").strip().lower()
    if kind in ("", "none"):
        return None
    if kind == "weapon":
        try:
            range_val = max(0, int(values.get("range") or 1))
        except (TypeError, ValueError):
            range_val = 1
        try:
            accuracy = int(values.get("accuracy_bonus") or 0)
        except (TypeError, ValueError):
            accuracy = 0
        attack_stat = common.canonical_stat_name(values.get("attack_stat") or "STR") or "STR"
        damage = str(values.get("damage") or "1d4").strip() or "1d4"
        # Attack verb names live on Manage actions (combat_attack), not here.
        return {
            "slot": sheet.WEAPON_SLOT,
            "range": range_val,
            "attack_stat": attack_stat,
            "accuracy_bonus": accuracy,
            "damage": damage,
            "req": _parse_req(values.get("weapon_req")),
            "tags": sheet.parse_tags(values.get("tags")),
        }
    if kind == "armor":
        try:
            base_ac = int(values.get("base_ac") or 10)
        except (TypeError, ValueError):
            base_ac = 10
        ac_stat = common.canonical_stat_name(values.get("ac_stat")) or None
        cap_raw = values.get("ac_stat_cap")
        ac_stat_cap: int | None
        if cap_raw is None or str(cap_raw).strip() == "":
            ac_stat_cap = None
        else:
            try:
                ac_stat_cap = int(cap_raw)
            except (TypeError, ValueError):
                ac_stat_cap = None
        block: dict[str, Any] = {
            "slot": sheet.ARMOR_SLOT,
            "base_ac": base_ac,
            "req": _parse_req(values.get("armor_req")),
        }
        if ac_stat:
            block["ac_stat"] = ac_stat
        if ac_stat_cap is not None:
            block["ac_stat_cap"] = ac_stat_cap
        return block
    return None


AGENT_SECTION_ID = "hit_points"


def _int_or_none(raw: Any) -> int | None:
    text = str(raw if raw is not None else "").strip()
    if not text:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def build_hit_points_section(session, entity) -> dict[str, Any]:
    del session
    block = sheet.get_hp_block(entity) if entity is not None else {}
    max_hp = block.get("max_hp")
    hp = block.get("hp")
    traits = sheet.get_traits(entity) if entity is not None else []
    dead = sheet.is_dead(entity) if entity is not None else False
    combat = sheet.combat_block(entity) if entity is not None else {}
    return {
        "title": "Combat",
        "hint": (
            f"Blank max HP means {state.DEFAULT_HP} when combat starts. "
            "Armor class comes from equipped armor (or 10 + DEX bonus). "
            "At 0 HP a character is downed: it skips its turns and cannot be attacked."
        ),
        "fields": [
            {
                "name": "max_hp",
                "label": "Max HP",
                "type": "number",
                "value": "" if max_hp is None else str(max_hp),
                "min": 1,
                "placeholder": str(state.DEFAULT_HP),
                "half": True,
            },
            {
                "name": "hp",
                "label": "Current HP",
                "type": "number",
                "value": "" if hp is None else str(hp),
                "min": 0,
                "placeholder": "same as max",
                "half": True,
            },
            {
                "name": "team",
                "label": "Team",
                "type": "text",
                "value": str(combat.get("team") or ""),
                "placeholder": "party" if getattr(entity, "is_player", False) else "foes",
                "half": True,
                "hint": (
                    "Suggested when combat starts; you can change it then. "
                    '"none" = only watches fights: can talk, but cannot attack or be attacked (a captive).'
                ),
            },
            {
                "name": "rank",
                "label": "Rank",
                "type": "number",
                "value": "" if combat.get("rank") in (None, "") else str(combat.get("rank")),
                "placeholder": "0",
                "half": True,
                "hint": "Highest rank on a team leads it (calls for surrender).",
            },
            {
                "name": "traits",
                "label": "Traits",
                "type": "text",
                "value": ", ".join(traits),
                "placeholder": "e.g. frail, ruthless, lethal",
                "hint": (
                    "Frail: dies at 0 HP instead of being downed (minions, skeletons). "
                    "Ruthless: can execute a downed foe within 5 ft during combat; "
                    "it dies at the start of the Ruthless character's next turn. "
                    "Lethal: when its side wins (every enemy downed, no surrender "
                    "accepted), it decides whether to finish off the downed enemies "
                    "(an AI decides in character; a player is asked)."
                ),
            },
            {
                "name": "dead",
                "label": "Dead (never takes a turn; untick to bring back)",
                "type": "checkbox",
                "value": dead,
            },
        ],
    }


def apply_hit_points_values(
    existing: dict[str, Any] | None,
    values: dict[str, Any],
) -> dict[str, Any] | None:
    max_hp = _int_or_none(values.get("max_hp"))
    hp = _int_or_none(values.get("hp"))
    block = dict(existing) if isinstance(existing, dict) else {}
    if "team" in values:
        team = " ".join(str(values.get("team") or "").strip().lower().split())
        if team:
            block["team"] = team
        else:
            block.pop("team", None)
    if "rank" in values:
        rank = _int_or_none(values.get("rank"))
        if rank:
            block["rank"] = rank
        else:
            block.pop("rank", None)
    if "traits" in values:
        traits = sheet.parse_tags(values.get("traits"))
        if traits:
            block["traits"] = traits
        else:
            block.pop("traits", None)
    if "dead" in values:
        raw_dead = values.get("dead")
        dead = (
            raw_dead
            if isinstance(raw_dead, bool)
            else str(raw_dead or "").strip().lower()
            in (
                "1",
                "true",
                "yes",
                "on",
            )
        )
        if dead:
            block["dead"] = True
        else:
            block.pop("dead", None)
    if max_hp is None and hp is None:
        block.pop("max_hp", None)
        block.pop("hp", None)
        return block or None
    if max_hp is None:
        max_hp = max(hp or 0, state.DEFAULT_HP)
    max_hp = max(1, max_hp)
    if hp is None:
        hp = max_hp
    block["max_hp"] = max_hp
    block["hp"] = max(0, min(hp, max_hp))
    return block
