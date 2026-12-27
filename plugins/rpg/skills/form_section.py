"""Agent create/edit form section: ability scores and skills without editing JSON."""

from __future__ import annotations

import sys
from typing import Any

dice = sys.modules["studio_plugin_rpg.skills.dice"]
sheet = sys.modules["studio_plugin_rpg.skills.sheet"]

SECTION_ID = "abilities"

STAT_LABELS = {
    "STR": "Strength",
    "DEX": "Dexterity",
    "CON": "Constitution",
    "INT": "Intelligence",
    "WIS": "Wisdom",
    "CHA": "Charisma",
}


def skills_to_text(skills: dict[str, int] | None) -> str:
    """``{"stealth": 3, "persuasion": 1}`` -> ``"persuasion 1, stealth 3"``."""
    if not skills:
        return ""
    return ", ".join(f"{name} {level}" for name, level in sorted(skills.items()))


def parse_skills_text(raw: Any) -> dict[str, int]:
    """Read ``stealth 3, persuasion: 1, lock picking=2`` into ``{name: level}``.

    The level is the last number in each comma-separated piece; a piece with
    no number counts as level 1. Blank pieces are skipped.
    """
    out: dict[str, int] = {}
    for part in str(raw or "").replace(";", ",").replace("\n", ",").split(","):
        piece = part.strip()
        if not piece:
            continue
        name, level = piece, 1
        for sep in (":", "=", "+"):
            if sep in piece:
                head, _, tail = piece.rpartition(sep)
                try:
                    name, level = head.strip(), int(tail.strip())
                except ValueError:
                    pass
                break
        else:
            head, _, tail = piece.rpartition(" ")
            if head:
                try:
                    name, level = head.strip(), int(tail.strip())
                except ValueError:
                    pass
        if name:
            out[name] = level
    return out


def build_abilities_section(session, entity) -> dict[str, Any]:
    del session
    data = sheet.get_sheet(entity) if entity is not None else None
    stats = data["stats"] if data else dice.normalize_stats(None)
    skills = data["skills"] if data else {}
    fields: list[dict[str, Any]] = [
        {
            "name": f"stat_{name}",
            "label": f"{name} ({STAT_LABELS[name]})",
            "type": "number",
            "value": str(stats[name]),
            "min": dice.MIN_STAT,
            "max": dice.MAX_STAT,
            "half": True,
        }
        for name in dice.STAT_NAMES
    ]
    fields.append(
        {
            "name": "skills",
            "label": "Skills (optional)",
            "type": "text",
            "value": skills_to_text(skills),
            "placeholder": "stealth 3, persuasion 1",
            "hint": (
                "Each skill adds its number to checks that use it, and to attacks "
                "with weapons tagged the same (crude weapons 2 → weapons tagged crude)."
            ),
        }
    )
    return {
        "title": "Ability scores",
        "hint": "10 is average, 14 is good, 18 is exceptional. Each 2 points over 10 adds +1 to rolls.",
        "fields": fields,
    }


def apply_abilities_values(
    existing: dict[str, Any] | None,
    values: dict[str, Any],
) -> dict[str, Any] | None:
    raw_stats: dict[str, int] = {}
    for name in dice.STAT_NAMES:
        raw = values.get(f"stat_{name}")
        if raw is None or str(raw).strip() == "":
            continue
        try:
            raw_stats[name] = int(float(str(raw).strip()))
        except ValueError:
            continue
    stats = dice.normalize_stats(raw_stats)
    skills = parse_skills_text(values.get("skills"))
    untouched = stats == dice.normalize_stats(None) and not skills
    if existing is None and untouched:
        # Keep private_data empty for agents that never needed a sheet.
        return None
    block = dict(existing) if isinstance(existing, dict) else {}
    block["stats"] = stats
    block["skills"] = skills
    return block
