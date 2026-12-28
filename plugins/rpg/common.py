"""Shared constants for the RPG plugin (loaded into sys.modules by rpg/__init__)."""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable

RPG_PLUGIN_ID = "rpg"
_STUDIO_PLUGINS_KEY = "_studio_plugins"
LEGACY_PLUGIN_IDS = frozenset({"inventory", "skills", "combat"})

# Ability scores in D&D order. Charisma was "CHM" before 2.0; saved sheets,
# actions and item requirements that still say CHM are read as CHA.
STAT_NAMES = ("STR", "DEX", "CON", "INT", "WIS", "CHA")
LEGACY_STAT_ALIASES = {"CHM": "CHA"}


def canonical_stat_name(name: object) -> str:
    """Upper-case a stat name and map legacy aliases (``chm`` -> ``CHA``)."""
    key = str(name or "").strip().upper()
    return LEGACY_STAT_ALIASES.get(key, key)


def studio_plugins_enabled(session, plugin_id: str = RPG_PLUGIN_ID) -> bool:
    raw = session.extensions.get(_STUDIO_PLUGINS_KEY) or {}
    enabled = raw.get("enabled") or []
    return plugin_id in enabled


def _has_field(cls, name: str) -> bool:
    return any(f.name == name for f in dataclasses.fields(cls))


def engine_supports_action_facts() -> bool:
    """True when the installed Engine can mark action outcomes as facts."""
    from campaign_rpg_engine.action_outcome import ActionOutcome

    return _has_field(ActionOutcome, "fact")


def fact_outcome(result: str, passive_result: str, *, about: Iterable[str] = (), **extra):
    """ActionOutcome whose witnessed line is an engine fact (plain outcome on older engines)."""
    from campaign_rpg_engine.action_outcome import ActionOutcome

    if engine_supports_action_facts():
        extra["fact"] = True
        extra["about"] = tuple(about)
    return ActionOutcome(result=result, passive_result=passive_result, **extra)
