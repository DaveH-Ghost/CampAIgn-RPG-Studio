"""Prompt block API helpers for campaign-rpg-studio (V0.4.1b)."""

from __future__ import annotations

from campaign_rpg_engine import (
    Session,
    default_prompt_blocks,
    enrich_blocks_with_previews,
    prompt_block_catalog,
    prompt_blocks_from_dicts,
    prompt_slot_catalog,
)
from campaign_rpg_engine.llm.client import lookup_prompt_messages
from campaign_rpg_engine.prompt_blocks import KNOWN_SLOT_NAMES
from campaign_rpg_engine.prompt_slots.registry import (
    get_prompt_slot_registration,
    list_registered_prompt_slots,
    render_registered_prompt_slot,
)

from backend.plugin_registry import is_prompt_slot_visible_in_catalog


def _resolve_prompt_agent_area(session: Session, agent_id: str | None = None):
    if agent_id is not None:
        agent = session.get_agent(agent_id)
        if agent is None:
            raise ValueError(f"Agent {agent_id!r} not found.")
    else:
        agent = session.get_active_agent()
    area = session.get_area_for_agent(agent)
    return agent, area


def _blocks_payload(session: Session, blocks, *, agent_id: str | None = None) -> dict[str, object]:
    agent, area = _resolve_prompt_agent_area(session, agent_id)
    ctx = session.build_prompt_context_for_agent(agent_id)
    return {
        "ok": True,
        "blocks": enrich_blocks_with_previews(
            blocks,
            ctx,
            agent=agent,
            area=area,
            session=session,
            vision_units=session.vision_units,
            units_per_tile=session.vision_units_per_tile,
            coordinate_mode=session.coordinate_mode,
            lorebooks=session._lorebooks,
            lorebook_char_budget=session.lorebook_char_budget,
            lorebook_scan_config=session.lorebook_scan_config,
            passive_vision=ctx.passive_vision,
        ),
        "uses_default": session.prompt_blocks_use_default(),
    }


def get_prompt_blocks(session: Session, *, agent_id: str | None = None) -> dict[str, object]:
    blocks = session.get_prompt_blocks()
    payload = _blocks_payload(session, blocks, agent_id=agent_id)
    payload["uses_default"] = session.prompt_blocks_use_default()
    return payload


def put_prompt_blocks(session: Session, items: list[dict[str, object]]) -> dict[str, object]:
    blocks, err = prompt_blocks_from_dicts(items)
    if err:
        return {"ok": False, "message": err}
    set_err = session.set_prompt_blocks(blocks)
    if set_err:
        return {"ok": False, "message": set_err}
    return get_prompt_blocks(session)


def reset_prompt_blocks(session: Session) -> dict[str, object]:
    session.reset_prompt_blocks()
    # Enabled plugins keep their prompt text after a reset to the default layout.
    from backend.plugin_registry import add_enabled_plugin_prompt_slots

    add_enabled_plugin_prompt_slots(session)
    return get_prompt_blocks(session)


def preview_prompt_blocks(
    session: Session,
    items: list[dict[str, object]],
    *,
    agent_id: str | None = None,
) -> dict[str, object]:
    try:
        agent, area = _resolve_prompt_agent_area(session, agent_id)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    blocks, err = prompt_blocks_from_dicts(items)
    if err:
        return {"ok": False, "message": err}
    ctx = session.build_prompt_context_for_agent(agent_id)
    return {
        "ok": True,
        "blocks": enrich_blocks_with_previews(
            blocks,
            ctx,
            agent=agent,
            area=area,
            session=session,
            vision_units=session.vision_units,
            units_per_tile=session.vision_units_per_tile,
            coordinate_mode=session.coordinate_mode,
            lorebooks=session._lorebooks,
            lorebook_char_budget=session.lorebook_char_budget,
            lorebook_scan_config=session.lorebook_scan_config,
            passive_vision=ctx.passive_vision,
        ),
    }


def get_prompt_slots(session: Session, agent_id: str | None = None) -> dict[str, object]:
    if agent_id is not None and session.get_agent(agent_id) is None:
        return {"ok": False, "message": f"Agent {agent_id!r} not found."}
    agent, area = _resolve_prompt_agent_area(session, agent_id)
    ctx = session.build_prompt_context_for_agent(agent_id)
    slots = prompt_slot_catalog(ctx)
    seen = {item["name"] for item in slots}
    for name in list_registered_prompt_slots():
        if name in KNOWN_SLOT_NAMES or name in seen:
            continue
        if not is_prompt_slot_visible_in_catalog(session, name):
            continue
        reg = get_prompt_slot_registration(name)
        preview = render_registered_prompt_slot(
            name,
            session=session,
            agent=agent,
            area=area,
            ctx=ctx,
        )
        slots.append(
            {
                "name": name,
                "description": reg.description if reg else "",
                "preview": preview,
                "kind": "plugin",
            }
        )
        seen.add(name)
    return {
        "ok": True,
        "slots": slots,
        "editable_sections": sorted({"compound_rules", "output_format"}),
        "default_block_count": len(default_prompt_blocks()),
    }


def get_prompt_block_catalog_route(session: Session) -> dict[str, object]:
    catalog = prompt_block_catalog()
    block_types = []
    for entry in catalog["block_types"]:
        item = dict(entry)
        if item.get("type") == "plugin_slot":
            item["options"] = [
                opt
                for opt in item.get("options", [])
                if is_prompt_slot_visible_in_catalog(session, str(opt.get("name", "")))
            ]
        block_types.append(item)
    return {
        "ok": True,
        "block_types": block_types,
        "slot_settings": catalog["slot_settings"],
        "lorebook_slot": catalog["lorebook_slot"],
        "fixed_layout": catalog["fixed_layout"],
        "section_defaults": catalog["section_defaults"],
    }


def prompt_message_fields(prompt: str | None) -> dict[str, object]:
    """Labeled [system, user] split for a prompt built by Session.build_prompt.

    Returns ``prompt_messages`` (role/content list) and ``prompt_display`` (both
    messages with clear headings) for Studio's debug views; empty if unknown.
    """
    if not prompt:
        return {}
    messages = lookup_prompt_messages(prompt)
    if messages is None:
        return {}
    return {
        "prompt_messages": messages.to_chat_messages(),
        "prompt_display": messages.format_labeled(),
    }
