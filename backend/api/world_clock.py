"""World clock routes: game time, GM set / skip."""

from __future__ import annotations

from fastapi import APIRouter

from backend.schemas import WorldClockPutRequest, WorldClockSkipRequest
from backend.session_store import get_session_store
from backend.world_clock_api import (
    api_get_world_clock,
    api_post_world_clock_skip,
    api_put_world_clock,
)

router = APIRouter()


@router.get("/api/world-clock")
def get_world_clock() -> dict[str, object]:
    return api_get_world_clock(get_session_store().session)


@router.put("/api/world-clock")
def put_world_clock(body: WorldClockPutRequest) -> dict[str, object]:
    return api_put_world_clock(
        get_session_store().session,
        enabled=body.enabled,
        day=body.day,
        hour=body.hour,
        minute=body.minute,
        seconds_per_round=body.seconds_per_round,
    )


@router.post("/api/world-clock/skip")
def post_world_clock_skip(body: WorldClockSkipRequest) -> dict[str, object]:
    return api_post_world_clock_skip(get_session_store().session, body.seconds)
