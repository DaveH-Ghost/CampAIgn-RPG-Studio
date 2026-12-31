"""LLM, hosting and undo settings routes."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from backend.hosting import get_hosting_settings, set_hosting_settings
from backend.provider_choice import provider_menu, set_provider_choice
from backend.schemas import HostingSettingsRequest, LlmSettingsRequest, UndoSettingsRequest
from backend.session_store import get_undo_settings, set_undo_steps
from backend.settings_api import get_llm_settings, put_llm_settings

router = APIRouter()


@router.get("/api/settings/llm")
def get_llm_settings_route() -> dict[str, object]:
    return get_llm_settings()


@router.put("/api/settings/llm")
def put_llm_settings_route(body: LlmSettingsRequest) -> dict[str, object]:
    return put_llm_settings(
        provider=body.provider,
        api_key=body.api_key,
        model=body.model,
        max_input_tokens=body.max_input_tokens,
        input_warning_percent=body.input_warning_percent,
        concurrent_llm_calls=body.concurrent_llm_calls,
        force_json=body.force_json,
        reasoning=body.reasoning,
    )


@router.get("/api/settings/hosting")
def get_hosting_settings_route() -> dict[str, object]:
    return get_hosting_settings()


@router.put("/api/settings/hosting")
def put_hosting_settings_route(body: HostingSettingsRequest) -> dict[str, object]:
    return set_hosting_settings(
        public_base_url=body.public_base_url,
        seat_ttl_hours=body.seat_ttl_hours,
    )


@router.get("/api/settings/undo")
def get_undo_settings_route() -> dict[str, object]:
    return get_undo_settings()


@router.put("/api/settings/undo")
def put_undo_settings_route(body: UndoSettingsRequest) -> dict[str, object]:
    return set_undo_steps(body.undo_steps)


class ProviderChoiceRequest(BaseModel):
    tag: str = ""
    cache_percent: int | None = None


@router.get("/api/settings/provider")
def get_provider_menu_route(cache_percent: int | None = None) -> dict[str, object]:
    """OpenRouter providers for the model, cheapest first at *cache_percent*."""
    return provider_menu(cache_percent)


@router.put("/api/settings/provider")
def put_provider_choice_route(body: ProviderChoiceRequest) -> dict[str, object]:
    return set_provider_choice(body.tag, body.cache_percent)
