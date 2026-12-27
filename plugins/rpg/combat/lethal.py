"""Lethal trait: winners finish off downed enemies when the fight ends.

Rule: once every enemy of a Lethal character is downed or dead (and no
surrender was accepted between them), that character can kill any downed
enemy it can reach after combat ends, without spending an action.

In Studio the GM decides: a fight normally ends by itself once a side is
all down, but while such kills are possible it stays open, the log says
"The fight is won" once, and the Combat panel shows who would die and offers
"End combat — Lethal finishes them" or "End combat — spare them". Teams with an accepted surrender are not enemies,
so their downed members are safe. "Reach" = in the same area.
"""

from __future__ import annotations

import sys

state = sys.modules["studio_plugin_rpg.combat.state"]
sheet = sys.modules["studio_plugin_rpg.combat.sheet"]
teams = sys.modules["studio_plugin_rpg.combat.teams"]

TRAIT = "lethal"


def _can_act(agent) -> bool:
    if sheet.is_dead(agent) or sheet.is_downed(agent):
        return False
    conditions = sys.modules.get("studio_plugin_rpg.conditions")
    return not (conditions is not None and conditions.is_stunned(agent))


def _fighters(session) -> list:
    out = []
    for aid in teams.fight_teams(session):
        agent = session.get_agent(aid)
        if agent is not None:
            out.append(agent)
    return out


def finishing_blows(session) -> list[tuple]:
    """(killer, victim) pairs Lethal would carry out if combat ended now."""
    if not state.combat_active(session):
        return []
    fighters = _fighters(session)
    pairs: list[tuple] = []
    taken: set[str] = set()
    for killer in fighters:
        if not sheet.has_trait(killer, TRAIT) or not _can_act(killer):
            continue
        enemies = [o for o in fighters if teams.relation(session, killer.id, o.id) == "enemy"]
        if not enemies or any(not sheet.is_downed(o) for o in enemies if not sheet.is_dead(o)):
            continue  # someone on the other side is still standing
        area = session.get_area_for_agent(killer)
        for victim in enemies:
            if victim.id in taken or sheet.is_dead(victim):
                continue
            if session.get_area_for_agent(victim) is not area:
                continue
            pairs.append((killer, victim))
            taken.add(victim.id)
    return pairs


def carry_out(session) -> list[str]:
    """Kill everyone in finishing_blows; returns the event lines."""
    lines = []
    for killer, victim in finishing_blows(session):
        sheet.write_dead(session, victim, True)
        line = f"[Death] {killer.name} finishes off {victim.name} after the fight."
        session.emit_area_event(line)
        lines.append(line)
    return lines


def panel_sections(session) -> list[dict]:
    """End combat choice when Lethal kills are possible (else None = plain button)."""
    pairs = finishing_blows(session)
    if not pairs:
        return []
    who = ", ".join(f"{v.name} (by {k.name})" for k, v in pairs)
    return [
        {
            "type": "text",
            "content": f"The fight is won. Lethal: if you end combat, these die: {who}.",
        },
        {
            "type": "button",
            "id": "end_combat",
            "label": "End combat — Lethal finishes them",
            "params": {"lethal": True},
        },
        {
            "type": "button",
            "id": "end_combat",
            "label": "End combat — spare them",
            "params": {"lethal": False},
        },
    ]
