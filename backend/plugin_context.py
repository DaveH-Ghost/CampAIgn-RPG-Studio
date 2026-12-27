"""Plugin host context bridging Studio plugins to engine registries (1.2.0)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from campaign_rpg_engine import (
    register_interaction_handler,
    register_prompt_slot,
    register_turn_verb,
)

EventListener = Callable[..., None]


@dataclass
class PluginManifest:
    plugin_id: str
    label: str
    version: str = "1"
    description: str = ""
    source_path: str = ""
    panel: dict[str, Any] = field(default_factory=dict)
    panel_builder: Callable[[Any], dict[str, Any]] | None = None
    event_listeners: list[tuple[str, EventListener]] = field(default_factory=list)
    prompt_slots: list[tuple[str, Any, str]] = field(default_factory=list)
    handler_ids: list[str] = field(default_factory=list)
    turn_verb_ids: list[str] = field(default_factory=list)
    panel_actions: dict[str, Callable[..., dict[str, Any]]] = field(default_factory=dict)
    interact_template_vars: list[dict[str, str]] = field(default_factory=list)
    player_turn_assist: Callable[[Any], list[dict[str, Any]]] | None = None
    # (kind, section_id, private_key, builder, apply_values, after_save)
    entity_form_sections: list[tuple[str, str, str, Callable, Callable | None, Callable | None]] = (
        field(default_factory=list)
    )
    # fn(session, agent, compound_turn) -> (compound_turn, note | None)
    turn_filters: list[Callable[..., Any]] = field(default_factory=list)
    # fn(session, agent) -> None, at the start of the agent's turn (before overrides / LLM)
    turn_start_hooks: list[Callable[..., Any]] = field(default_factory=list)
    # fn(session, agent) -> (compound_turn | None, note | None)
    turn_overrides: list[Callable[..., Any]] = field(default_factory=list)
    # fn(session, agent) -> None, after the agent's turn succeeded
    after_turn_hooks: list[Callable[..., Any]] = field(default_factory=list)
    # fn(session, agent) -> list[str]: map status words (dead, downed, rooted)
    token_statuses: list[Callable[..., Any]] = field(default_factory=list)
    # (list(session, agent) -> [question], answer(session, agent, question_id, option) -> dict)
    player_questions: list[tuple[Callable[..., Any], Callable[..., Any]]] = field(
        default_factory=list
    )
    # (export(session, agent) -> dict | None, apply(session, agent, data) -> str | None)
    agent_template_data: list[tuple[Callable[..., Any], Callable[..., Any]]] = field(
        default_factory=list
    )

    def to_catalog_dict(self, *, enabled: bool) -> dict[str, Any]:
        return {
            "id": self.plugin_id,
            "label": self.label,
            "version": self.version,
            "description": self.description,
            "enabled": enabled,
            "source_path": self.source_path,
        }


_STUDIO_PLUGINS_KEY = "_studio_plugins"


def _plugin_enabled(session, plugin_id: str) -> bool:
    raw = session.extensions.get(_STUDIO_PLUGINS_KEY) or {}
    enabled = raw.get("enabled") or []
    return plugin_id in enabled


class PluginContext:
    """Capability surface passed to ``register(ctx)``."""

    def __init__(self, manifest: PluginManifest) -> None:
        self._manifest = manifest

    @property
    def plugin_id(self) -> str:
        return self._manifest.plugin_id

    def on(self, event: str, listener: EventListener) -> None:
        self._manifest.event_listeners.append((event.strip(), listener))

    def register_handler(
        self,
        handler_id: str,
        handler: Callable,
        *,
        description: str = "",
        validate_params: Callable | None = None,
        param_fields: list[dict[str, Any]] | None = None,
        summary_template: str = "",
    ) -> None:
        cleaned = handler_id.strip()
        register_interaction_handler(
            cleaned,
            handler,
            description=description,
            validate_params=validate_params,
            param_fields=param_fields,
            summary_template=summary_template,
        )
        if cleaned and cleaned not in self._manifest.handler_ids:
            self._manifest.handler_ids.append(cleaned)

    def register_turn_verb(
        self,
        verb_id: str,
        executor: Callable,
        *,
        description: str = "",
        validate_turn: Callable | None = None,
        path_range: int | None = None,
        path_target_from_turn: Callable | None = None,
        path_range_from_turn: Callable | None = None,
    ) -> None:
        cleaned = verb_id.strip()
        register_turn_verb(
            cleaned,
            executor,
            description=description,
            validate_turn=validate_turn,
            path_range=path_range,
            path_target_from_turn=path_target_from_turn,
            path_range_from_turn=path_range_from_turn,
        )
        if cleaned and cleaned not in self._manifest.turn_verb_ids:
            self._manifest.turn_verb_ids.append(cleaned)

    def register_prompt_slot(
        self,
        name: str,
        renderer: Callable,
        *,
        description: str = "",
    ) -> None:
        slot_name = name.strip()
        self._manifest.prompt_slots.append((slot_name, renderer, description))
        plugin_id = self.plugin_id

        def wrapped(session, agent, area, ctx, options):
            if not _plugin_enabled(session, plugin_id):
                return ""
            return renderer(session, agent, area, ctx, options)

        register_prompt_slot(slot_name, wrapped, description=description)

    def set_panel(self, panel: dict[str, Any]) -> None:
        self._manifest.panel = dict(panel)

    def set_panel_builder(self, builder: Callable[[Any], dict[str, Any]]) -> None:
        """Build the Plugins tab panel from live session state when fetched."""
        self._manifest.panel_builder = builder

    def register_panel_action(
        self,
        action_id: str,
        handler: Callable[..., dict[str, Any]],
    ) -> None:
        self._manifest.panel_actions[action_id.strip()] = handler

    def register_interact_template_vars(
        self,
        vars: list[dict[str, str]],
    ) -> None:
        """
        Extra ``{name}`` placeholders for interact result/passive help and docs.

        Each item needs ``name`` and ``description``. Substitution is still up to
        the plugin's handlers (e.g. format templates when returning ActionOutcome).
        """
        for item in vars:
            name = str(item.get("name", "")).strip()
            description = str(item.get("description", "")).strip()
            if not name or not description:
                continue
            self._manifest.interact_template_vars.append({"name": name, "description": description})

    def register_player_turn_assist(
        self,
        builder: Callable[[Any], list[dict[str, Any]]],
    ) -> None:
        """
        Contribute verb-target rows for the Studio player-turn panel.

        *builder(session)* returns a list of ``{id, label, verbs: [str]}`` for
        the active agent (or empty). Host merges results from enabled plugins.
        """
        self._manifest.player_turn_assist = builder

    def register_turn_filter(self, fn: Callable[..., Any]) -> None:
        """
        Adjust a compound turn just before it runs (LLM and manual turns).

        *fn(session, agent, compound_turn)* returns ``(compound_turn, note)``;
        *note* (or ``None``) is added to the turn message. Only runs while the
        plugin is enabled for the session.
        """
        self._manifest.turn_filters.append(fn)

    def register_turn_override(self, fn: Callable[..., Any]) -> None:
        """
        Replace an agent's whole turn before the LLM is asked (e.g. stunned).

        *fn(session, agent)* returns ``(compound_turn, note)`` to play that turn
        instead (no LLM call; a player's submitted turn is ignored), or
        ``(None, None)`` to carry on normally.
        """
        self._manifest.turn_overrides.append(fn)

    def register_turn_start(self, fn: Callable[..., Any]) -> None:
        """
        Run *fn(session, agent)* when that agent's turn starts, before any turn
        override and before the prompt is built (e.g. resolve a prepared action).
        """
        self._manifest.turn_start_hooks.append(fn)

    def register_after_turn(self, fn: Callable[..., Any]) -> None:
        """Run *fn(session, agent)* after that agent's turn succeeded (countdowns)."""
        self._manifest.after_turn_hooks.append(fn)

    def register_player_questions(
        self, list_fn: Callable[..., Any], answer_fn: Callable[..., Any]
    ) -> None:
        """
        Ask a player something outside their turn (accept a surrender?).

        ``list_fn(session, agent)`` returns open questions for that character:
        ``[{"id": str, "text": str, "options": [{"id": str, "label": str}]}]``.
        They reach the join client as ``questions`` in the player view.
        ``answer_fn(session, agent, question_id, option_id)`` returns
        ``{"ok": bool, "message": str}``.
        """
        self._manifest.player_questions.append((list_fn, answer_fn))

    def register_token_status(self, fn: Callable[..., Any]) -> None:
        """
        Add status words to a character's map token: *fn(session, agent)* returns
        a list such as ``["downed"]``. Shown to the GM and to players (styling and
        tooltip), never sent to the AI.
        """
        self._manifest.token_statuses.append(fn)

    def register_agent_template_data(
        self,
        export: Callable[..., Any],
        apply: Callable[..., Any],
    ) -> None:
        """
        Carry plugin data (e.g. inventory) inside saved agent templates.

        *export(session, agent)* returns a JSON-safe dict (or ``None`` for
        nothing); it is stored under ``template["plugin_data"][plugin_id]``.
        *apply(session, new_agent, data)* restores it when the template is
        loaded and may return a short note for the toast.
        """
        self._manifest.agent_template_data.append((export, apply))

    def register_entity_form_section(
        self,
        kind: str,
        section_id: str,
        builder: Callable[..., dict[str, Any]],
        *,
        private_key: str = "",
        apply_values: Callable[[dict[str, Any] | None, dict[str, Any]], dict[str, Any] | None]
        | None = None,
        after_save: Callable[..., str | None] | None = None,
    ) -> None:
        """
        Add a Plugins-group section on create/edit entity modals.

        *kind* is ``\"object\"`` or ``\"agent\"``.
        *builder(session, entity_or_none)* returns ``{title, fields}`` where fields
        use the same shapes as handler ``param_fields`` (plus optional ``value``).
        *apply_values(existing_block, field_values)* returns the new private_data
        sub-object, or ``None`` to remove *private_key*.
        *after_save(session, entity, field_values)* (optional) runs after the
        dialog saved the entity, for changes outside private_data (e.g. giving
        items); it may return a short note for the toast. A section needs
        *private_key* + *apply_values*, *after_save*, or both.
        """
        cleaned_kind = kind.strip().lower()
        if cleaned_kind not in ("object", "agent"):
            raise ValueError("entity form section kind must be 'object' or 'agent'")
        cleaned_id = section_id.strip()
        cleaned_key = (private_key or "").strip()
        if not cleaned_id:
            raise ValueError("section_id must be non-empty")
        if bool(cleaned_key) != (apply_values is not None):
            raise ValueError("private_key and apply_values go together")
        if not cleaned_key and after_save is None:
            raise ValueError("give private_key + apply_values, after_save, or both")
        self._manifest.entity_form_sections.append(
            (cleaned_kind, cleaned_id, cleaned_key, builder, apply_values, after_save)
        )
