"""World editing routes: area CRUD, app-owned entity private data, inactive toggle."""

from __future__ import annotations

from fastapi import APIRouter

from backend.agent_inactive_api import set_agent_inactive
from backend.agent_memory_api import edit_agent_memory, get_agent_memory
from backend.area_api import create_area as api_create_area
from backend.area_api import delete_area as api_delete_area
from backend.area_api import edit_area as api_edit_area
from backend.entity_private_data_api import put_entity_private_data
from backend.schemas import (
    AgentInactiveRequest,
    AgentMemoryEditRequest,
    CreateAreaRequest,
    DeleteAreaRequest,
    EditAreaRequest,
    EntityPrivateDataRequest,
)
from backend.session_store import get_session_store

router = APIRouter()


@router.put("/api/entity-private-data")
def put_entity_private_data_route(body: EntityPrivateDataRequest) -> dict[str, object]:
    """Set app-owned private_data on an agent or object (not CLI / LLM)."""
    return put_entity_private_data(
        get_session_store().session,
        entity_id=body.entity_id.strip(),
        private_data=body.private_data,
    )


@router.post("/api/agent-inactive")
def post_agent_inactive(body: AgentInactiveRequest) -> dict[str, object]:
    """GM toggle: make an agent inactive (no turns, no AI calls, no memory) or wake it."""
    return set_agent_inactive(
        get_session_store().session,
        agent_id=body.agent_id.strip(),
        inactive=body.inactive,
    )


@router.get("/api/agent-memory")
def get_agent_memory_route(agent_id: str) -> dict[str, object]:
    """GM memory window: a character's notebook, memories, people and desk (read only)."""
    return get_agent_memory(get_session_store().session, agent_id=agent_id.strip())


@router.post("/api/agent-memory")
def post_agent_memory_route(body: AgentMemoryEditRequest) -> dict[str, object]:
    """GM memory window: add, correct or remove a memory, or set a person's note."""
    return edit_agent_memory(get_session_store().session, body)


@router.post("/api/create-area")
def post_create_area(body: CreateAreaRequest) -> dict[str, object]:
    """Create a new empty area (same pattern as /api/event)."""
    session = get_session_store().session
    return api_create_area(
        session,
        area_id=body.area_id.strip().lower(),
        description=body.description,
        width=body.width,
        height=body.height,
        tags=body.tags,
    )


@router.post("/api/edit-area")
def post_edit_area(body: EditAreaRequest) -> dict[str, object]:
    """Edit an area description and/or grid size."""
    session = get_session_store().session
    return api_edit_area(
        session,
        area_id=body.area_id.strip().lower(),
        description=body.description,
        width=body.width,
        height=body.height,
        tags=body.tags,
    )


@router.post("/api/delete-area")
def post_delete_area(body: DeleteAreaRequest) -> dict[str, object]:
    """Delete an area (clears objects/agents first; refuses last agent / last area)."""
    session = get_session_store().session
    return api_delete_area(session, area_id=body.area_id.strip().lower())
