"""World clock HTTP helpers (game time in a 24-hour day; engine ``session.world_clock``)."""

from __future__ import annotations

from typing import Any

from campaign_rpg_engine import Session

from backend.initiative import attach_initiative_to_snapshot
from backend.snapshot_compat import studio_snapshot


def _response(session: Session, message: str) -> dict[str, Any]:
    snap = studio_snapshot(session, include_private=True)
    attach_initiative_to_snapshot(snap, session)
    return {
        "ok": True,
        "message": message,
        "world_clock": session.world_clock.to_public_dict(),
        "snapshot": snap,
    }


def api_get_world_clock(session: Session) -> dict[str, Any]:
    return {"ok": True, "world_clock": session.world_clock.to_public_dict()}


def api_put_world_clock(
    session: Session,
    *,
    enabled: bool | None = None,
    day: int | None = None,
    hour: int | None = None,
    minute: int | None = None,
    seconds_per_round: int | None = None,
) -> dict[str, Any]:
    result = session.set_world_clock(
        enabled=enabled,
        day=day,
        hour=hour,
        minute=minute,
        seconds_per_round=seconds_per_round,
    )
    if not result.ok:
        return {"ok": False, "message": result.message}
    return _response(session, result.message)


def api_post_world_clock_skip(session: Session, seconds: int) -> dict[str, Any]:
    result = session.skip_world_clock(seconds)
    if not result.ok:
        return {"ok": False, "message": result.message}
    return _response(session, result.message)
