"""set_object_blocking reference handler — make an object block movement or let people through.

An unlocked cage door, a raised portcullis, a cleared rockfall. By default it
changes this object; name another object in the area to work it from afar
(a lever that opens a gate across the room).
"""

from __future__ import annotations


def _yes_no(raw: str) -> bool | None:
    value = str(raw or "").strip().lower()
    if value in ("yes", "true", "block", "1"):
        return True
    if value in ("no", "false", "pass", "0"):
        return False
    return None


def validate_set_object_blocking_params(params: dict[str, str]) -> str | None:
    if _yes_no(params.get("blocks", "")) is None:
        return "set_object_blocking requires blocks yes|no."
    return None


def _find_object(area, raw: str):
    wanted = raw.strip()
    for other in getattr(area, "objects", None) or []:
        if other.id == wanted:
            return other
    lowered = wanted.lower()
    for other in getattr(area, "objects", None) or []:
        if other.name.lower() == lowered:
            return other
    return None


def set_object_blocking(session, area, agent, obj, action) -> str | None:
    del session, agent
    params = action.handler_params
    blocks = _yes_no(params.get("blocks", ""))
    if blocks is None:
        return "set_object_blocking requires blocks yes|no."
    raw_target = str(params.get("object") or "").strip()
    target = obj if not raw_target or raw_target == "_self" else _find_object(area, raw_target)
    if target is None:
        return f"There is no {raw_target!r} here."
    target.blocks_movement = blocks
    return None
