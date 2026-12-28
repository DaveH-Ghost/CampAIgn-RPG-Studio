"""GM toggle: make an agent inactive (asleep) or active again (Affinity 3 step 0d)."""

from __future__ import annotations

from backend.initiative import advance, current_actor_id, initiative_enabled
from backend.snapshot_compat import studio_snapshot

ENGINE_TOO_OLD = (
    "This engine version has no inactive characters yet. Update CampAIgn-RPG-Engine to use this."
)


def engine_supports_inactive(session) -> bool:
    return hasattr(session, "set_agent_inactive")


def set_agent_inactive(session, *, agent_id: str, inactive: bool) -> dict[str, object]:
    """Flip an agent's inactive status; waking catches it up on recent area events."""
    if not engine_supports_inactive(session):
        return {"ok": False, "message": ENGINE_TOO_OLD}
    result = session.set_agent_inactive(agent_id, inactive)
    payload: dict[str, object] = {"ok": result.ok, "message": result.message}
    if not result.ok:
        return payload
    agent = session.get_agent(agent_id)
    # Don't leave initiative waiting on someone who can't act.
    if (
        inactive
        and agent is not None
        and initiative_enabled(session)
        and current_actor_id(session) == agent.id
    ):
        advance(session)
    payload["snapshot"] = studio_snapshot(session, include_private=True)
    return payload
