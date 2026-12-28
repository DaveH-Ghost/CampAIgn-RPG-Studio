"""Lethal trait: a winner may finish off the downed enemies when the fight ends.

Rule: once every enemy of a Lethal character is downed or dead (and no
surrender was accepted between them), the fight is over and that character
decides, for the downed enemies it can reach, whether to finish them off.

- An AI killer answers in character through a short out-of-turn prompt
  (finish or spare, with a line to say), right when the fight ends.
- A player killer gets a question card (join client, and the GM's question
  card on the main screen). The fight still ends right away; the downed wait.
- Spared enemies stay downed: they can be healed, tied up, searched or looted.
- Teams with an accepted surrender are not enemies, so their downed are safe.
  "Reach" = in the same area.

Waiting player decisions live in the combat extension (they outlive the fight)::

    {"lethal_pending": {"<killer id>": ["<victim id>", ...]}}
"""

from __future__ import annotations

import logging
import sys
from typing import Any

from pydantic import BaseModel, Field

state = sys.modules["studio_plugin_rpg.combat.state"]
sheet = sys.modules["studio_plugin_rpg.combat.sheet"]
teams = sys.modules["studio_plugin_rpg.combat.teams"]

TRAIT = "lethal"
QUESTION_PREFIX = "lethal:"
logger = logging.getLogger(__name__)


class LethalReply(BaseModel):
    """What an AI winner does with the enemies lying downed at its feet."""

    reasoning: str = Field(description="Private: why, in one or two sentences.")
    say: str = Field(default="", description="What you say out loud, if anything.")
    finish: bool = Field(description="true = finish them off, false = spare them.")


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
    """(killer, victim) pairs a Lethal winner could carry out right now."""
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


def _pending(session) -> dict[str, list[str]]:
    ext = state.ensure_combat_state(session)
    raw = ext.get("lethal_pending")
    if not isinstance(raw, dict):
        raw = {}
        ext["lethal_pending"] = raw
    return raw


def _names(session, ids) -> str:
    return ", ".join(a.name for a in (session.get_agent(i) for i in ids) if a is not None)


def _still_at_mercy(session, killer, victim_ids) -> list:
    """Victims still downed (not healed, not dead) in the killer's area."""
    if killer is None or not _can_act(killer):
        return []
    area = session.get_area_for_agent(killer)
    out = []
    for vid in victim_ids:
        victim = session.get_agent(vid)
        if victim is None or sheet.is_dead(victim) or not sheet.is_downed(victim):
            continue
        if session.get_area_for_agent(victim) is area:
            out.append(victim)
    return out


def _carry_out(session, killer, victims, finish: bool, say: str = "") -> list[str]:
    lines = []
    about = [killer.id, *(victim.id for victim in victims)]
    said = f' {killer.name} says: "{say.strip()}"' if say.strip() else ""
    if finish:
        for i, victim in enumerate(victims):
            sheet.write_dead(session, victim, True)
            line = f"[Death] {killer.name} finishes off {victim.name} after the fight."
            lines.append(line + (said if i == 0 else ""))
    else:
        lines.append(
            f"[Lethal] {killer.name} spares {_names(session, [v.id for v in victims])}.{said}"
        )
    for line in lines:
        state.emit_fact(session, line, about=about)
    return lines


# --- when the fight is won ------------------------------------------------------


def ask_ai(session, killer, victims) -> LethalReply | None:
    """Out-of-turn prompt: does *killer* finish off the downed *victims*?"""
    from campaign_rpg_engine.llm.client import get_structured_turn
    from campaign_rpg_engine.llm.prompt_messages import PromptMessages

    who = _names(session, [v.id for v in victims])
    base = session.build_prompt_messages(killer.id)
    question = (
        "\n\n=== OUT OF TURN: THE FIGHT IS WON ===\n"
        "This is not your turn. Ignore the turn format above.\n"
        f"The fight is over and your side won. Lying downed and helpless near you: {who}.\n"
        "Finish them: they die now.\n"
        "Spare them: they stay downed; they can be tied up, questioned, searched or "
        "left behind.\n"
        "Decide as your character would. Your reasoning is private; say is what you "
        "say out loud (may be empty).\n"
        'Answer only with JSON: {"reasoning": "...", "say": "...", "finish": true or false}.'
    )
    prompt = PromptMessages(system=base.system, user=base.user + question)
    response = get_structured_turn(prompt, LethalReply)
    parsed = getattr(response, "parsed", None)
    return parsed if isinstance(parsed, LethalReply) else None


def decide_when_won(session) -> None:
    """Call while combat is still active, right before it ends: winners decide."""
    by_killer: dict[str, tuple[Any, list]] = {}
    for killer, victim in finishing_blows(session):
        by_killer.setdefault(killer.id, (killer, []))[1].append(victim)
    for killer, victims in by_killer.values():
        if killer.is_player:
            _pending(session)[killer.id] = [v.id for v in victims]
            continue
        try:
            reply = ask_ai(session, killer, victims)
        except Exception:  # noqa: BLE001 - no LLM: the trait's default
            logger.exception("Lethal decision from %s failed", killer.name)
            reply = None
        if reply is None:
            reply = LethalReply(reasoning="(no answer)", say="", finish=True)
        logger.info("Lethal decision from %s: %s (%s)", killer.name, reply.finish, reply.reasoning)
        _carry_out(session, killer, victims, reply.finish, reply.say)


def clear(session) -> None:
    state.ensure_combat_state(session).pop("lethal_pending", None)


# --- player killers -------------------------------------------------------------


def questions_for(session, agent) -> list[dict[str, Any]]:
    victims = _still_at_mercy(session, agent, _pending(session).get(agent.id) or [])
    if not victims:
        return []
    who = _names(session, [v.id for v in victims])
    return [
        {
            "id": f"{QUESTION_PREFIX}{agent.id}",
            "text": (
                f"The fight is won. {who} {'lie' if len(victims) > 1 else 'lies'} "
                "downed at your mercy (Lethal)."
            ),
            "gm_text": (
                f"The fight is won. {who} {'lie' if len(victims) > 1 else 'lies'} "
                f"downed at {agent.name}'s mercy (Lethal). Finish them off or spare them?"
            ),
            "options": [
                {"id": "finish", "label": "Finish them off"},
                {"id": "spare", "label": "Spare them"},
            ],
        }
    ]


def answer_question(session, agent, question_id: str, option: str) -> dict[str, Any]:
    del question_id
    victims = _still_at_mercy(session, agent, _pending(session).pop(agent.id, None) or [])
    if not victims:
        return {"ok": False, "message": "Nobody is at your mercy any more."}
    lines = _carry_out(session, agent, victims, option == "finish")
    return {"ok": True, "message": " ".join(lines)}
