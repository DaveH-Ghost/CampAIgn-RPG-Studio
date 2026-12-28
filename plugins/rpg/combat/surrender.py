"""Surrender: a team leader gives up for the whole team; other leaders answer.

- Verb ``surrender`` (no target): only the current leader of a team, during
  combat, as their action. It applies to the whole team, players included.
- Every other team still fighting them (not already at peace) is asked at
  once. AI leaders answer right after the turn through a short out-of-turn
  prompt (accept or refuse, with a reason). Player leaders get a question
  card in the join client; the GM can also answer from the Combat panel.
- Accepted: a truce between the two teams. Executions between them are
  called off. A team at peace with every other team still in the fight
  leaves the turn order; its downed members are safe.
- With 3+ teams, each team answers for itself.

Pending offers live in the combat extension::

    {"surrenders": {"<team>": {"by": "<agent id>", "answers": {"<team>": null|true|false}}}}
"""

from __future__ import annotations

import logging
import sys
from typing import Any

from campaign_rpg_engine.action_outcome import ActionOutcome
from pydantic import BaseModel, Field

state = sys.modules["studio_plugin_rpg.combat.state"]
sheet = sys.modules["studio_plugin_rpg.combat.sheet"]
attack = sys.modules["studio_plugin_rpg.combat.attack"]
teams = sys.modules["studio_plugin_rpg.combat.teams"]

VERB = "surrender"
QUESTION_PREFIX = "surrender:"
logger = logging.getLogger(__name__)


class SurrenderReply(BaseModel):
    """What an AI leader answers when another team surrenders."""

    reasoning: str = Field(description="Private: why, in one or two sentences.")
    say: str = Field(default="", description="What you call out to them, if anything.")
    accept: bool = Field(description="true = accept the surrender, false = keep fighting.")


# --- state --------------------------------------------------------------------


def _offers(session) -> dict[str, Any]:
    ext = state.ensure_combat_state(session)
    raw = ext.get("surrenders")
    if not isinstance(raw, dict):
        raw = {}
        ext["surrenders"] = raw
    return raw


def clear_all(session) -> None:
    state.ensure_combat_state(session)["surrenders"] = {}


def pending(session) -> list[tuple[str, str]]:
    """(surrendering team, answering team) pairs still waiting for an answer."""
    out = []
    for team, offer in _offers(session).items():
        for other, answer in (offer.get("answers") or {}).items():
            if answer is None:
                out.append((team, other))
    return out


def _team_out(session, team: str) -> bool:
    """At peace with every other team: the team has left the fight."""
    others = [t for t in teams.team_names(session) if t != team]
    return bool(others) and all(teams.at_peace(session, team, t) for t in others)


def _name(session, agent_id: str | None) -> str:
    agent = session.get_agent(agent_id or "")
    return agent.name if agent is not None else "nobody"


# --- calling it -----------------------------------------------------------------


def why_cannot_surrender(session, agent) -> str | None:
    if not state.combat_active(session):
        return "There is no fight to surrender."
    team = teams.team_of(session, agent.id)
    if not team:
        return "You are not on a team in this fight."
    if not teams.is_leader(session, agent.id):
        lead = teams.leader(session, team)
        return f"Only your team's leader ({_name(session, lead)}) can surrender for the {team}."
    if team in _offers(session) and any(t == team for t, _ in pending(session)):
        return "Your surrender is already waiting for an answer."
    if not _opponents(session, team):
        return "Nobody is fighting your team."
    return None


def _opponents(session, team: str) -> list[str]:
    return [
        t
        for t in teams.team_names(session)
        if t != team and not teams.at_peace(session, team, t) and teams.leader(session, t)
    ]


def surrender_turn_verb(session, agent, area, turn):
    del area, turn
    problem = why_cannot_surrender(session, agent)
    if problem:
        return problem
    team = teams.team_of(session, agent.id)
    others = _opponents(session, team)
    _offers(session)[team] = {"by": agent.id, "answers": {t: None for t in others}}
    asked = ", ".join(f"{_name(session, teams.leader(session, t))} ({t})" for t in others)
    attack.queue_area_event(
        session,
        f"[Surrender] {agent.name} surrenders for the {team} and asks for mercy. "
        f"Waiting for an answer from: {asked}.",
    )
    return ActionOutcome(
        result=f"You surrender for the {team}. Now the other side decides.",
        passive_result=f"{agent.name} calls out a surrender for the {team}.",
    )


# --- answering --------------------------------------------------------------------


def answer(session, team: str, other: str, accept: bool, *, by: str = "", say: str = "") -> str:
    """Record *other*'s answer to *team*'s surrender; returns the event text."""
    offer = _offers(session).get(team)
    if not offer or (offer.get("answers") or {}).get(other, False) is not None:
        return ""
    offer["answers"][other] = bool(accept)
    who = by or _name(session, teams.leader(session, other))
    reason = f' {who} says: "{say.strip()}"' if say.strip() else ""
    if accept:
        teams.add_truce(session, team, other)
        _call_off_executions(session, team, other)
        text = f"[Surrender] {who} accepts the surrender of the {team} for the {other}.{reason}"
    else:
        text = (
            f"[Surrender] {who} refuses the surrender of the {team}; the {other} fight on.{reason}"
        )
    session.emit_area_event(text)
    _leave_fight_if_done(session, team)
    return text


def _call_off_executions(session, team_a: str, team_b: str) -> None:
    execution = sys.modules.get("studio_plugin_rpg.combat.execution")
    if execution is None:
        return
    for executor_id, info in list(execution.pending_executions(session).items()):
        target_id = str((info or {}).get("target") or "")
        pair = {teams.team_of(session, executor_id), teams.team_of(session, target_id)}
        if pair == {team_a, team_b}:
            execution.cancel(session, executor_id)


def _leave_fight_if_done(session, team: str) -> None:
    if not _team_out(session, team):
        return
    from backend.initiative import get_initiative_state, put_initiative

    init = get_initiative_state(session)
    order = list(init.get("order") or [])
    leaving = set(teams.members(session, team))
    kept = [aid for aid in order if aid not in leaving]
    if kept == order:
        return
    index = int(init.get("index") or 0)
    current = order[index] if 0 <= index < len(order) else None
    if current in kept:
        new_index = kept.index(current)
    else:
        # The current turn belonged to the leaving team: move on to the next fighter.
        after = [aid for aid in order[index + 1 :] if aid in kept]
        new_index = kept.index(after[0]) if after else 0
    put_initiative(session, order=kept, index=new_index if kept else 0)
    session.emit_area_event(f"[Surrender] The {team} lay down their arms and leave the fight.")
    fighting = [t for t in teams.team_names(session) if not _team_out(session, t)]
    still_hostile = any(
        not teams.at_peace(session, a, b) for a in fighting for b in fighting if a != b
    )
    if not still_hostile:
        session.emit_area_event("[Combat] Nobody is left to fight; the battle is over.")
        # Really over: the turn order goes away, so the side that gave up can talk,
        # hand over keys and walk off again (otherwise they'd never get a turn).
        attack.end_combat(session)


# --- AI leaders -----------------------------------------------------------------


def ask_ai(session, leader_agent, team: str) -> SurrenderReply | None:
    """Out-of-turn prompt: should *leader_agent* accept *team*'s surrender?"""
    from campaign_rpg_engine.llm.client import get_structured_turn
    from campaign_rpg_engine.llm.prompt_messages import PromptMessages

    offer = _offers(session).get(team) or {}
    by_name = _name(session, offer.get("by"))
    my_team = teams.team_of(session, leader_agent.id)
    base = session.build_prompt_messages(leader_agent.id)
    question = (
        "\n\n=== OUT OF TURN: A SURRENDER ===\n"
        "This is not your turn. Ignore the turn format above.\n"
        f"{by_name}, leader of the {team}, surrenders for their whole team and asks "
        f"for mercy. You lead the {my_team}, so you decide for your side.\n"
        "Accept: you stop fighting the "
        f"{team}; they leave the fight and their fallen are spared.\n"
        "Refuse: the fight goes on.\n"
        "Your reasoning is private; say is what you call out to them (may be empty).\n"
        'Answer only with JSON: {"reasoning": "...", "say": "...", "accept": true or false}.'
    )
    prompt = PromptMessages(system=base.system, user=base.user + question)
    response = get_structured_turn(prompt, SurrenderReply)
    parsed = getattr(response, "parsed", None)
    return parsed if isinstance(parsed, SurrenderReply) else None


def answer_ai_leaders(session, agent) -> None:
    """After-turn hook: AI leaders answer any surrender waiting on them."""
    del agent
    if not state.plugin_enabled(session) or not state.combat_active(session):
        return
    for team, other in pending(session):
        lead_id = teams.leader(session, other)
        lead = session.get_agent(lead_id or "")
        if lead is None or lead.is_player:
            continue  # a player (or the GM) answers this one
        try:
            reply = ask_ai(session, lead, team)
        except Exception:  # noqa: BLE001 - no LLM: leave it for the GM
            logger.exception("Surrender answer from %s failed", lead.name)
            reply = None
        if reply is None:
            continue
        logger.info("Surrender answer from %s: %s (%s)", lead.name, reply.accept, reply.reasoning)
        answer(session, team, other, reply.accept, by=lead.name, say=reply.say)


# --- player questions and GM panel ---------------------------------------------


def questions_for(session, agent) -> list[dict[str, Any]]:
    if not state.combat_active(session):
        return []
    out = []
    for team, other in pending(session):
        if teams.leader(session, other) != agent.id:
            continue
        by_name = _name(session, (_offers(session).get(team) or {}).get("by"))
        out.append(
            {
                "id": f"{QUESTION_PREFIX}{team}",
                "text": (
                    f"{by_name} surrenders for the {team}. You lead the {other}: "
                    "accept and let them leave the fight, or fight on?"
                ),
                # Read by the GM, after "<name> decides:" on the main screen.
                "gm_text": (
                    f"{by_name} surrenders for the {team}. Accept for the {other} "
                    "and let them leave the fight, or fight on?"
                ),
                "options": [
                    {"id": "accept", "label": "Accept surrender"},
                    {"id": "refuse", "label": "Fight on"},
                ],
            }
        )
    return out


def answer_question(session, agent, question_id: str, option: str) -> dict[str, Any]:
    team = question_id[len(QUESTION_PREFIX) :]
    other = teams.team_of(session, agent.id)
    if (team, other) not in pending(session) or teams.leader(session, other) != agent.id:
        return {"ok": False, "message": "That surrender is no longer waiting on you."}
    text = answer(session, team, other, option == "accept", by=agent.name)
    return {"ok": True, "message": text or "Answered."}


def panel_sections(session) -> list[dict[str, Any]]:
    """Combat panel: let the GM answer for any team (player leaders, or no LLM)."""
    rows: list[dict[str, Any]] = []
    for team, other in pending(session):
        lead = _name(session, teams.leader(session, other))
        rows.append(
            {
                "type": "text",
                "content": f"The {team} surrender. Waiting on {lead} for the {other}.",
            }
        )
        for accept, label in ((True, "Accept"), (False, "Refuse")):
            rows.append(
                {
                    "type": "button",
                    "id": "answer_surrender",
                    "label": f"{label} for the {other}",
                    "params": {"team": team, "other": other, "accept": accept},
                }
            )
    return rows


def answer_surrender_action(session, params: dict[str, Any]) -> dict[str, Any]:
    team = str(params.get("team") or "")
    other = str(params.get("other") or "")
    if (team, other) not in pending(session):
        return {"ok": False, "message": "That surrender is no longer waiting for an answer."}
    accept = params.get("accept") in (True, "true", "True", 1, "1")
    text = answer(session, team, other, accept)
    return {"ok": True, "message": text}


def register(ctx) -> None:
    ctx.register_turn_verb(
        VERB,
        surrender_turn_verb,
        description="Team leader only: surrender for your whole team (no target)",
    )
    ctx.register_after_turn(answer_ai_leaders)
    ctx.register_player_questions(questions_for, answer_question)
    ctx.register_panel_action("answer_surrender", answer_surrender_action)
