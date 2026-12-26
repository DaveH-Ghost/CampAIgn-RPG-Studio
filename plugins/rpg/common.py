"""Shared constants for the RPG plugin (loaded into sys.modules by rpg/__init__)."""

from __future__ import annotations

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
