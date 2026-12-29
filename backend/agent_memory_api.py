"""GM memory window: see and fix a character's Affinity 3 memory (Step 8)."""

from __future__ import annotations

from typing import Any

NOT_SUPPORTED = "This character's memory has no memory window (only Affinity 3 does)."


def _module(session, agent_id: str):
    agent = session.get_agent(agent_id)
    if agent is None:
        return None, None, {"ok": False, "message": f"Agent {agent_id!r} not found."}
    module = agent.memory.module
    if not hasattr(module, "memory_overview"):
        return agent, None, {"ok": False, "message": NOT_SUPPORTED}
    return agent, module, None


def get_agent_memory(session, *, agent_id: str) -> dict[str, Any]:
    agent, module, err = _module(session, agent_id)
    if err:
        return err
    return {
        "ok": True,
        "agent": {"id": agent.id, "name": agent.name},
        "overview": module.memory_overview(),
    }


def _names(session, ids: list[str]) -> dict[str, str]:
    names: dict[str, str] = {}
    for agent_id in ids:
        other = session.get_agent(agent_id)
        if other is not None:
            names[other.id] = other.name
    return names


def _resolve_ids(session, ids: list[str]) -> list[str]:
    """Agent ids or names -> ids (unknown ones are passed on; the module checks dots)."""
    out: list[str] = []
    for raw in ids:
        key = (raw or "").strip()
        if not key:
            continue
        other = session.get_agent(key)
        out.append(other.id if other is not None else key)
    return out


def edit_agent_memory(session, body) -> dict[str, Any]:
    """Apply one GM edit: add, edit or remove a memory, or set a person's note."""
    agent, module, err = _module(session, body.agent_id.strip())
    if err:
        return err
    op = body.op
    turn = int(getattr(session, "session_turn", 0) or 0)
    try:
        if op == "add":
            about = _resolve_ids(session, body.about or [])
            told_by = _resolve_ids(session, [body.told_by])[0] if body.told_by else None
            if agent.id in about or told_by == agent.id:
                return {"ok": False, "message": "A memory can't be about its own character."}
            module.gm_add_memory(
                body.text or "",
                body.kind or "did",
                importance=body.importance if body.importance is not None else 5,
                about=about,
                names=_names(session, [*about, *([told_by] if told_by else [])]),
                told_by=told_by,
                change=body.change,
                turn=turn,
            )
            message = "Memory added."
        elif op == "edit":
            module.gm_edit_memory(
                body.memory_id or "",
                text=body.text,
                importance=body.importance,
                change=body.change,
                turn=turn,
            )
            message = "Memory corrected."
        elif op == "remove":
            module.gm_remove_memory(body.memory_id or "", turn=turn)
            message = "Memory removed (kept in the save, hidden from the character)."
        elif op == "note":
            person = _resolve_ids(session, [body.person_id or ""])
            if not person:
                return {"ok": False, "message": "Pick a person."}
            name = _names(session, person).get(person[0], "")
            module.gm_set_person_note(person[0], body.note or "", name=name, turn=turn)
            message = "Person note saved."
        else:
            return {"ok": False, "message": f"Unknown memory edit {op!r}."}
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    return {
        "ok": True,
        "message": message,
        "agent": {"id": agent.id, "name": agent.name},
        "overview": module.memory_overview(),
    }
