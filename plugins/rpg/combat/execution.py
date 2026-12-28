"""Ruthless trait: prepare an execution on a downed foe, resolve it next turn.

Rules (Dave, Dec 2026):
- During combat a Ruthless character can spend its action (verb ``execute``)
  on a downed opponent within 5 ft (one tile).
- The execution resolves at the start of that character's next turn and kills
  the target outright.
- It is canceled if, by then, the executioner is more than 5 ft from the
  target (moved or pushed), is incapacitated (stunned, downed or dead), the
  target is back above 0 HP, or combat ended (End combat clears them all).
- Everyone nearby sees the warning, so allies get a round to react.

Pending executions live in the combat extension::

    {"executions": {"<executioner id>": {"target": "<target id>"}}}
"""

from __future__ import annotations

import sys
from typing import Any

from campaign_rpg_engine.action_outcome import ActionOutcome
from campaign_rpg_engine.grid import chebyshev_distance

state = sys.modules["studio_plugin_rpg.combat.state"]
sheet = sys.modules["studio_plugin_rpg.combat.sheet"]
attack = sys.modules["studio_plugin_rpg.combat.attack"]

VERB = "execute"
TRAIT = "ruthless"
REACH = 1  # tiles (5 ft)


# --- state ------------------------------------------------------------------


def _pending(session) -> dict[str, dict[str, Any]]:
    ext = state.ensure_combat_state(session)
    raw = ext.get("executions")
    if not isinstance(raw, dict):
        raw = {}
        ext["executions"] = raw
    return raw


def pending_executions(session) -> dict[str, str]:
    """``{executioner_id: target_id}`` for every prepared execution."""
    out: dict[str, str] = {}
    for executor_id, row in list(_pending(session).items()):
        target = str((row or {}).get("target") or "").strip()
        if target:
            out[str(executor_id)] = target
    return out


def executions_on(session, target_id: str) -> list[str]:
    """Executioner ids that have prepared an execution on *target_id*."""
    return [eid for eid, tid in pending_executions(session).items() if tid == target_id]


def clear_all(session) -> None:
    state.ensure_combat_state(session)["executions"] = {}


def cancel(session, executor_id: str) -> str | None:
    """Drop a prepared execution; returns the target id it was aimed at."""
    row = _pending(session).pop(executor_id, None)
    return str((row or {}).get("target") or "") or None


# --- rules ------------------------------------------------------------------


def _incapacitated(agent) -> str | None:
    if sheet.is_dead(agent):
        return "is dead"
    if sheet.is_downed(agent):
        return "is downed"
    conditions = sys.modules.get("studio_plugin_rpg.conditions")
    if conditions is not None and conditions.is_stunned(agent):
        return "is stunned"
    return None


def _in_reach(session, agent, target) -> bool:
    area = session.get_area_for_agent(agent)
    if area is None or session.get_area_for_agent(target) is not area:
        return False
    return chebyshev_distance(agent.position, target.position) <= REACH


def why_cannot_execute(session, agent, target) -> str | None:
    """Reason *agent* cannot start an execution on *target* right now (None = it can)."""
    if not state.combat_active(session):
        return "You can only execute someone during combat."
    if not sheet.has_trait(agent, TRAIT):
        return "Only a Ruthless character can execute a downed foe."
    if not attack.in_fight(session, agent.id):
        return "You are not in the fight."
    if target is None:
        return "No such target."
    if target.id == agent.id:
        return "You cannot execute yourself."
    if sheet.is_dead(target):
        return f"{target.name} is already dead."
    if not sheet.is_downed(target):
        return f"{target.name} is not downed; you can only execute a downed foe."
    teams = sys.modules.get("studio_plugin_rpg.combat.teams")
    if teams is not None and teams.relation(session, agent.id, target.id) in ("ally", "truce"):
        return f"{target.name} is not your enemy."
    if not _in_reach(session, agent, target):
        return f"{target.name} is not within 5 ft of you."
    return None


def downed_in_reach(session, agent) -> list:
    """Downed characters this agent could execute right now."""
    area = session.get_area_for_agent(agent)
    if area is None:
        return []
    return [o for o in area.agents if why_cannot_execute(session, agent, o) is None]


def execute_turn_verb(session, agent, area, turn):
    """Verb ``execute``: prepare an execution (resolves at the start of the next turn)."""
    del area
    target = session.get_agent((turn.target or "").strip())
    problem = why_cannot_execute(session, agent, target)
    if problem:
        return problem
    _pending(session)[agent.id] = {"target": target.id}
    attack.queue_area_event(
        session,
        f"[Execution] {agent.name} prepares to execute {target.name}. "
        f"{target.name} dies at the start of {agent.name}'s next turn unless "
        f"{target.name} is healed, or {agent.name} is downed, stunned or moved more "
        "than 5 ft away (just wounding them does not stop it).",
    )
    return ActionOutcome(
        result=(
            f"You stand over {target.name}, ready to finish them. Unless you are "
            f"downed, stunned or moved away, or {target.name} is healed, "
            f"{target.name} dies at the start of your next turn."
        ),
        passive_result=f"{agent.name} stands over the downed {target.name}, ready to finish them.",
    )


def validate_execute_turn(turn) -> str | None:
    target = (turn.target or "").strip()
    if not target.startswith("agent_"):
        return f"ERR:INVALID_TARGET: {VERB} needs the downed agent's id (agent_*)"
    return None


def _range_unless_rooted(session, agent, area, turn) -> int:
    del session, area, turn
    conditions = sys.modules.get("studio_plugin_rpg.conditions")
    if conditions is not None and conditions.is_rooted(agent):
        return -1
    return REACH


def _target_from_turn(turn):
    return (turn.target or "").strip() or None


def resolve_at_turn_start(session, agent) -> None:
    """Start-of-turn hook: carry out or cancel this agent's prepared execution."""
    if not state.plugin_enabled(session):
        return
    if agent.id not in _pending(session):
        return
    target_id = cancel(session, agent.id)
    target = session.get_agent(target_id or "")
    if target is None or sheet.is_dead(target):
        return
    if not state.combat_active(session):
        return
    reason = None
    why = _incapacitated(agent)
    if why:
        reason = f"{agent.name} {why}"
    elif not sheet.is_downed(target):
        reason = f"{target.name} is back on their feet"
    elif not _in_reach(session, agent, target):
        reason = f"{agent.name} is no longer within 5 ft of {target.name}"
    if reason:
        session.emit_area_event(
            f"[Execution] {agent.name}'s execution of {target.name} fails: {reason}."
        )
        return
    sheet.write_dead(session, target, True)
    state.emit_fact(
        session,
        f"[Death] {target.name} is executed by {agent.name}.",
        about=[target.id, agent.id],
    )


def cancel_when_actor_drops(session, agent) -> None:
    """Executioner downed or killed: its prepared execution ends at once."""
    target_id = _pending(session).get(agent.id, {}).get("target")
    if not target_id:
        return
    cancel(session, agent.id)
    target = session.get_agent(str(target_id))
    if target is not None:
        attack.queue_area_event(
            session,
            f"[Execution] {agent.name} falls; the execution of {target.name} is stopped.",
        )


def register(ctx) -> None:
    ctx.register_turn_verb(
        VERB,
        execute_turn_verb,
        description="Ruthless: prepare to execute a downed foe within 5 ft (target = agent id)",
        validate_turn=validate_execute_turn,
        path_target_from_turn=_target_from_turn,
        path_range_from_turn=_range_unless_rooted,
    )
    ctx.register_turn_start(resolve_at_turn_start)
