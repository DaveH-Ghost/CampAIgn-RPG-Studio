"""Chronicle memory editor (Jan 2 2027): see and change what a character remembers.

The GM opens it from the Edit agent window or the agent's right-click menu. Other
memory modules have no editor and say so. Edits are GM changes like area or entity
edits: they are not turn undo steps.
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from typing import Any

from campaign_rpg_engine.memory_modules.chronicle import PLACE_PREFIX, area_label


@contextmanager
def gm_looking(session):
    """Prompt previews and the editor are the GM looking, not the character
    remembering: lookups made meanwhile don't count as recalls (forgetting)."""
    with ExitStack() as stack:
        for area in session.areas.values():
            for agent in area.agents:
                peek = getattr(getattr(agent.memory, "module", None), "peek", None)
                if peek is not None:
                    stack.enter_context(peek())
        yield


def _chronicle(session, agent_id: str):
    agent = session.get_agent(agent_id)
    if agent is None:
        return None, None, f"Agent {agent_id!r} not found."
    module = getattr(agent.memory, "module", None)
    if getattr(module, "module_id", "") != "chronicle":
        return agent, None, None
    return agent, module, None


def _desk(session, agent, module) -> str:
    """The memory part of the prompt as the AI gets it now. Builds the desk, so it can
    run a lookup (and make missing vectors): only when the GM opens that view."""
    area = session.get_area_for_agent(agent)
    if area is None:
        return ""
    with module.peek():  # the GM looking is not a lookup: no recalls counted
        return agent.memory.render_prompt_block(agent, area)


def _view(session, agent, module, *, desk: bool = False) -> dict[str, Any]:
    view = module.memory_view()
    people = [
        {"key": a.id, "name": a.name}
        for a in sorted(
            (a for ar in session.areas.values() for a in ar.agents), key=lambda a: a.name.lower()
        )
        if a.id != agent.id
    ]
    places = [
        {"key": PLACE_PREFIX + area_label(area_id), "name": area_label(area_id)}
        for area_id in sorted(session.areas)
    ]
    return {
        "ok": True,
        "supported": True,
        "agent_id": agent.id,
        "agent_name": agent.name,
        "module_id": "chronicle",
        **view,
        **({"desk": _desk(session, agent, module)} if desk else {}),
        "people": people,
        "places": places,
    }


def get_memory(session, agent_id: str, *, desk: bool = False) -> dict[str, Any]:
    agent, module, error = _chronicle(session, agent_id)
    if error:
        return {"ok": False, "message": error}
    if module is None:
        module_id = getattr(agent.memory, "module_id", "") or "unknown"
        return {
            "ok": True,
            "supported": False,
            "agent_id": agent.id,
            "agent_name": agent.name,
            "module_id": module_id,
            "message": f"The {module_id} memory module has no editor. Chronicle does.",
        }
    return _view(session, agent, module, desk=desk)


def _change(session, agent_id: str, change) -> dict[str, Any]:
    agent, module, error = _chronicle(session, agent_id)
    if error:
        return {"ok": False, "message": error}
    if module is None:
        return {"ok": False, "message": "Only Chronicle memory can be edited."}
    try:
        change(module)
    except (KeyError, ValueError) as exc:
        return {"ok": False, "message": str(exc).strip("'\"")}
    return _view(session, agent, module)


def add_memory(session, agent_id: str, fields: dict[str, Any]) -> dict[str, Any]:
    return _change(session, agent_id, lambda m: m.add_memory(**fields))


def edit_memory(session, agent_id: str, uid: int, fields: dict[str, Any]) -> dict[str, Any]:
    return _change(session, agent_id, lambda m: m.edit_memory(uid, **fields))


def remove_memory(session, agent_id: str, uid: int) -> dict[str, Any]:
    return _change(session, agent_id, lambda m: m.remove_memory(uid))


def set_card(session, agent_id: str, key: str, fields: dict[str, Any]) -> dict[str, Any]:
    return _change(session, agent_id, lambda m: m.set_card(key, **fields))


def remove_card(session, agent_id: str, key: str) -> dict[str, Any]:
    return _change(session, agent_id, lambda m: m.remove_card(key))
