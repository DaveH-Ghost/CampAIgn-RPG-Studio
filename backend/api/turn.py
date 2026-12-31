"""Turn routes: LLM turn, manual player turn, undo."""

from __future__ import annotations

from fastapi import APIRouter

from backend.auto_run import auto_playing, auto_status, resume_auto, start_auto, stop_auto
from backend.schemas import ManualTurnRequest, TurnRequest
from backend.session_store import get_session_store
from backend.turn_runner import run_llm_turn, run_manual_turn

router = APIRouter()


AUTO_BUSY = {"ok": False, "message": "Auto is playing the round. Wait, or press Stop."}


@router.post("/api/turn")
def post_turn(body: TurnRequest) -> dict[str, object]:
    if auto_playing():
        return AUTO_BUSY
    return run_llm_turn(
        get_session_store().session,
        agent_id=body.agent_id,
        include_examples=body.include_examples,
    )


@router.post("/api/turn/manual")
def post_manual_turn(body: ManualTurnRequest) -> dict[str, object]:
    if auto_playing():
        return AUTO_BUSY
    result = run_manual_turn(
        get_session_store().session,
        body.compound_turn,
        agent_id=body.agent_id,
    )
    if result.get("ok"):
        resume_auto()
    return result


@router.get("/api/auto")
def get_auto() -> dict[str, object]:
    return {"ok": True, **auto_status()}


@router.post("/api/auto/start")
def post_auto_start() -> dict[str, object]:
    return start_auto()


@router.post("/api/auto/stop")
def post_auto_stop() -> dict[str, object]:
    return stop_auto("the GM")


@router.get("/api/turn/undo")
def get_turn_undo_status() -> dict[str, object]:
    return get_session_store().undo_status()


@router.post("/api/turn/undo")
def post_turn_undo() -> dict[str, object]:
    return get_session_store().undo_turn()
