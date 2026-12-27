"""Installed plugin registry and per-session enablement (1.2.0)."""

from __future__ import annotations

from typing import Any

from campaign_rpg_engine import unregister_event_listeners

from backend.plugin_context import PluginManifest

_STUDIO_PLUGINS_KEY = "_studio_plugins"

_REGISTRY: dict[str, PluginManifest] = {}


def _default_studio_plugin_state() -> dict[str, Any]:
    return {"enabled": [], "config": {}}


def get_studio_plugin_state(session) -> dict[str, Any]:
    raw = session.extensions.get(_STUDIO_PLUGINS_KEY)
    if not isinstance(raw, dict):
        raw = _default_studio_plugin_state()
        session.extensions[_STUDIO_PLUGINS_KEY] = raw
    if "enabled" not in raw or not isinstance(raw["enabled"], list):
        raw["enabled"] = []
    if "config" not in raw or not isinstance(raw["config"], dict):
        raw["config"] = {}
    return raw


def is_plugin_enabled(session, plugin_id: str) -> bool:
    state = get_studio_plugin_state(session)
    return plugin_id in state["enabled"]


def plugin_id_owning_handler(handler_id: str) -> str | None:
    for manifest in list_installed_plugins():
        if handler_id in manifest.handler_ids:
            return manifest.plugin_id
    return None


def plugin_id_owning_turn_verb(verb_id: str) -> str | None:
    for manifest in list_installed_plugins():
        if verb_id in manifest.turn_verb_ids:
            return manifest.plugin_id
    return None


def plugin_id_owning_prompt_slot(slot_name: str) -> str | None:
    for manifest in list_installed_plugins():
        for name, _, _ in manifest.prompt_slots:
            if name == slot_name:
                return manifest.plugin_id
    return None


def is_handler_visible_in_catalog(session, handler_id: str) -> bool:
    owner = plugin_id_owning_handler(handler_id)
    if owner is None:
        return True
    return is_plugin_enabled(session, owner)


def is_turn_verb_visible_in_catalog(session, verb_id: str) -> bool:
    owner = plugin_id_owning_turn_verb(verb_id)
    if owner is None:
        return True
    return is_plugin_enabled(session, owner)


def is_prompt_slot_visible_in_catalog(session, slot_name: str) -> bool:
    owner = plugin_id_owning_prompt_slot(slot_name)
    if owner is None:
        return True
    return is_plugin_enabled(session, owner)


def merged_interact_template_vars(session) -> list[dict[str, str]]:
    """Core interact template vars plus those from enabled plugins."""
    from campaign_rpg_engine import interact_template_var_help

    items: list[dict[str, str]] = []
    for entry in interact_template_var_help():
        items.append({**entry, "source": "core"})
    for manifest in list_installed_plugins():
        if not is_plugin_enabled(session, manifest.plugin_id):
            continue
        for entry in manifest.interact_template_vars:
            name = entry["name"]
            items.append(
                {
                    "name": name,
                    "placeholder": "{" + name + "}",
                    "description": entry["description"],
                    "source": "plugin",
                    "plugin_id": manifest.plugin_id,
                    "plugin_label": manifest.label,
                }
            )
    return items


def merged_player_turn_assist(session) -> list[dict[str, Any]]:
    """Merge ``{id, label, verbs}`` rows from enabled plugins' turn-assist builders.

    Rows with the same ``id`` (e.g. combat equip + inventory drop for one sword)
    are combined so the player UI shows a single entry with all verbs. A row
    with its own ``target`` (e.g. "Loot Healing potion" -> "<agent> <item>")
    stays a separate entry.
    """
    by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for manifest in list_installed_plugins():
        if not is_plugin_enabled(session, manifest.plugin_id):
            continue
        builder = manifest.player_turn_assist
        if builder is None:
            continue
        rows = builder(session) or []
        for row in rows:
            if not isinstance(row, dict):
                continue
            target_id = str(row.get("id", "")).strip()
            if not target_id:
                continue
            verbs_raw = row.get("verbs") or []
            verbs = [str(v).strip() for v in verbs_raw if str(v).strip()]
            label = str(row.get("label") or target_id)
            explicit = str(row.get("target") or "").strip()
            key = f"{target_id}\n{explicit}" if explicit else target_id
            if key not in by_id:
                order.append(key)
                by_id[key] = {
                    "id": target_id,
                    "label": label,
                    "verbs": list(verbs),
                    "plugin_id": manifest.plugin_id,
                }
                if explicit:
                    by_id[key]["target"] = explicit
                continue
            existing = by_id[key]
            seen = set(existing["verbs"])
            for verb in verbs:
                if verb not in seen:
                    existing["verbs"].append(verb)
                    seen.add(verb)
            # Prefer equipped marker / richer label from combat assist: keep an
            # "[equipped]" label; otherwise prefer the longer label.
            if "[equipped]" not in existing["label"] and (
                "[equipped]" in label or len(label) > len(existing["label"])
            ):
                existing["label"] = label
            if manifest.plugin_id == "rpg":
                existing["plugin_id"] = "rpg"
    return [by_id[tid] for tid in order]


def list_installed_plugins() -> list[PluginManifest]:
    return [_REGISTRY[pid] for pid in sorted(_REGISTRY)]


def get_plugin_manifest(plugin_id: str) -> PluginManifest | None:
    return _REGISTRY.get(plugin_id)


def register_plugin_manifest(manifest: PluginManifest) -> None:
    if manifest.plugin_id in _REGISTRY:
        raise ValueError(f"Duplicate plugin id {manifest.plugin_id!r}")
    _REGISTRY[manifest.plugin_id] = manifest


def clear_plugin_registry_for_tests() -> None:
    _REGISTRY.clear()


def bind_enabled_plugin(session, plugin_id: str) -> str | None:
    manifest = _REGISTRY.get(plugin_id)
    if manifest is None:
        return f"Unknown plugin {plugin_id!r}."
    from campaign_rpg_engine.events.registry import register_event_listener

    unregister_event_listeners(plugin_id)
    for event, listener in manifest.event_listeners:
        register_event_listener(event, listener, plugin_id=plugin_id)
    return None


def unbind_enabled_plugin(session, plugin_id: str) -> None:
    del session
    unregister_event_listeners(plugin_id)


def _plugin_prompt_slot_names(plugin_id: str) -> list[str]:
    manifest = _REGISTRY.get(plugin_id)
    if manifest is None:
        return []
    return list(dict.fromkeys(name for name, _renderer, _desc in manifest.prompt_slots if name))


def add_plugin_prompt_slots(session, plugin_id: str) -> list[str]:
    """Add the plugin's prompt slots to the session layout if missing.

    Since 2.0 the prompt order is fixed (plugin slots sit in the user message
    just before passive vision), so there is nothing for the GM to arrange:
    enabling a plugin puts its prompt text in. Returns the slot names added.
    """
    from campaign_rpg_engine.prompt_blocks import PromptBlock

    names = _plugin_prompt_slot_names(plugin_id)
    if not names:
        return []
    blocks = list(session.get_prompt_blocks())
    present = {b.name for b in blocks if b.type in ("slot", "plugin_slot")}
    missing = [name for name in names if name not in present]
    if not missing:
        return []
    insert_at = next(
        (i for i, b in enumerate(blocks) if b.type == "slot" and b.name == "passive_vision"),
        len(blocks),
    )
    blocks[insert_at:insert_at] = [PromptBlock(type="plugin_slot", name=name) for name in missing]
    err = session.set_prompt_blocks(blocks)
    return [] if err else missing


def remove_plugin_prompt_slots(session, plugin_id: str) -> list[str]:
    """Remove the plugin's prompt slots from the session layout."""
    names = set(_plugin_prompt_slot_names(plugin_id))
    if not names:
        return []
    blocks = list(session.get_prompt_blocks())
    removed = [b.name for b in blocks if b.type == "plugin_slot" and b.name in names]
    if not removed:
        return []
    kept = [b for b in blocks if not (b.type == "plugin_slot" and b.name in names)]
    err = session.set_prompt_blocks(kept)
    return [] if err else removed


def add_enabled_plugin_prompt_slots(session) -> None:
    """Make sure every enabled plugin's prompt slots are in the layout."""
    for plugin_id in list(get_studio_plugin_state(session)["enabled"]):
        if plugin_id in _REGISTRY:
            add_plugin_prompt_slots(session, plugin_id)


def sync_enabled_plugins_for_session(session) -> None:
    """Bind listeners for all plugins enabled in *session*."""
    try:
        from studio_plugin_rpg.migrate import migrate_legacy_plugin_enablement

        migrate_legacy_plugin_enablement(session)
    except ImportError:
        pass
    state = get_studio_plugin_state(session)
    for plugin_id in list(state["enabled"]):
        if plugin_id in _REGISTRY:
            bind_enabled_plugin(session, plugin_id)
    # Saves from before 2.0 may have a plugin enabled without its prompt slots.
    add_enabled_plugin_prompt_slots(session)


def enable_plugin(session, plugin_id: str) -> dict[str, Any]:
    if plugin_id not in _REGISTRY:
        return {"ok": False, "message": f"Unknown plugin {plugin_id!r}."}
    state = get_studio_plugin_state(session)
    if plugin_id not in state["enabled"]:
        state["enabled"].append(plugin_id)
    err = bind_enabled_plugin(session, plugin_id)
    if err:
        return {"ok": False, "message": err}
    added = add_plugin_prompt_slots(session, plugin_id)
    from campaign_rpg_engine import emit_session_event

    emit_session_event(session, "session_loaded")
    message = f"Enabled plugin {plugin_id!r}."
    if added:
        message += f" Added to the prompt: {', '.join(added)}."
    return {"ok": True, "message": message, "prompt_slots_added": added}


def disable_plugin(session, plugin_id: str) -> dict[str, Any]:
    state = get_studio_plugin_state(session)
    state["enabled"] = [pid for pid in state["enabled"] if pid != plugin_id]
    unbind_enabled_plugin(session, plugin_id)
    removed = remove_plugin_prompt_slots(session, plugin_id)
    message = f"Disabled plugin {plugin_id!r}."
    if removed:
        message += f" Removed from the prompt: {', '.join(removed)}."
    return {"ok": True, "message": message, "prompt_slots_removed": removed}


def run_panel_action(session, plugin_id: str, action_id: str, params: dict) -> dict[str, Any]:
    manifest = _REGISTRY.get(plugin_id)
    if manifest is None:
        return {"ok": False, "message": f"Unknown plugin {plugin_id!r}."}
    if not is_plugin_enabled(session, plugin_id):
        return {"ok": False, "message": f"Plugin {plugin_id!r} is not enabled."}
    handler = manifest.panel_actions.get(action_id)
    if handler is None:
        return {"ok": False, "message": f"Unknown panel action {action_id!r}."}
    try:
        result = handler(session, params)
    except Exception as exc:
        return {"ok": False, "message": str(exc)}
    if not isinstance(result, dict):
        return {"ok": True, "message": "Action completed."}
    return result


def get_plugin_panel(session, plugin_id: str) -> dict[str, Any]:
    manifest = _REGISTRY.get(plugin_id)
    if manifest is None:
        return {"ok": False, "message": f"Unknown plugin {plugin_id!r}."}
    if manifest.panel_builder is not None:
        try:
            panel = dict(manifest.panel_builder(session))
        except Exception as exc:
            return {"ok": False, "message": str(exc)}
    else:
        panel = dict(manifest.panel)
    return {
        "ok": True,
        "panel": panel,
        "enabled": is_plugin_enabled(session, plugin_id),
    }


def list_plugins_catalog(session) -> dict[str, Any]:
    state = get_studio_plugin_state(session)
    plugins = [
        manifest.to_catalog_dict(enabled=manifest.plugin_id in state["enabled"])
        for manifest in list_installed_plugins()
    ]
    return {"ok": True, "plugins": plugins}
