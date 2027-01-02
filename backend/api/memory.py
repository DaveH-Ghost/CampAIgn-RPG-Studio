"""Chronicle memory editor routes (Jan 2 2027)."""

from __future__ import annotations

from fastapi import APIRouter

from backend import memory_editor_api as editor
from backend.schemas import MemoryAddRequest, MemoryCardRequest, MemoryEditRequest
from backend.session_store import get_session_store

router = APIRouter()


def _session():
    return get_session_store().session


@router.get("/api/agents/{agent_id}/memory")
def get_memory(agent_id: str, desk: bool = False) -> dict[str, object]:
    """What the character remembers: memories and cards; with ``desk``, also the
    memory part of the prompt as the AI sees it now."""
    return editor.get_memory(_session(), agent_id, desk=desk)


@router.post("/api/agents/{agent_id}/memory")
def post_memory(agent_id: str, body: MemoryAddRequest) -> dict[str, object]:
    return editor.add_memory(_session(), agent_id, body.model_dump())


@router.put("/api/agents/{agent_id}/memory/{uid}")
def put_memory(agent_id: str, uid: int, body: MemoryEditRequest) -> dict[str, object]:
    return editor.edit_memory(_session(), agent_id, uid, body.model_dump(exclude_none=True))


@router.delete("/api/agents/{agent_id}/memory/{uid}")
def delete_memory(agent_id: str, uid: int) -> dict[str, object]:
    return editor.remove_memory(_session(), agent_id, uid)


@router.put("/api/agents/{agent_id}/memory-cards")
def put_memory_card(agent_id: str, body: MemoryCardRequest) -> dict[str, object]:
    fields = body.model_dump(exclude_none=True)
    key = fields.pop("key")
    return editor.set_card(_session(), agent_id, key, fields)


@router.delete("/api/agents/{agent_id}/memory-cards")
def delete_memory_card(agent_id: str, key: str) -> dict[str, object]:
    return editor.remove_card(_session(), agent_id, key)
