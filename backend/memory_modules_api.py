"""Memory module catalog for campaign-rpg-studio agent creation (V0.4.6 / 1.5.0)."""

from __future__ import annotations

from typing import Any

from campaign_rpg_engine import (
    AFFINITY2_DEFAULT_CHAR_BUDGET,
    AFFINITY2_DEFAULT_MAX_SUMMARY_CHARS,
    AFFINITY2_DEFAULT_SUMMARY_TAIL,
    AFFINITY2_DISPLAY_NAME,
    DEFAULT_CHAR_BUDGET,
    DEFAULT_MAX_SUMMARY_CHARS,
    DEFAULT_SUMMARY_INTERVAL,
    DEFAULT_SUMMARY_TAIL,
    DEFAULT_WINDOW,
    MAX_CHAR_BUDGET,
    MAX_MAX_SUMMARY_CHARS,
    MAX_WINDOW,
    MIN_CHAR_BUDGET,
    MIN_MAX_SUMMARY_CHARS,
    MIN_SUMMARY_INTERVAL,
    MIN_SUMMARY_TAIL,
    MIN_WINDOW,
    default_module_id,
    loaded_module_ids,
)

# Older modules kept loadable (old saves, and Affinity 2.0 builds on their code)
# but hidden from the create-agent dropdown. Recent turns (cheap, for mooks) and
# Affinity 2.0 (named NPCs) are the two offered choices.
HIDDEN_MEMORY_MODULE_IDS = frozenset({"salient_turns", "rolling_summary", "affinity"})


def _option(
    flag: str,
    label: str,
    *,
    default: int,
    minimum: int,
    maximum: int | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "flag": flag,
        "label": label,
        "default": default,
        "min": minimum,
    }
    if maximum is not None:
        data["max"] = maximum
    return data


def _summary_options(
    *,
    max_chars_default: int = DEFAULT_MAX_SUMMARY_CHARS,
    tail_default: int = DEFAULT_SUMMARY_TAIL,
) -> list[dict[str, Any]]:
    return [
        _option(
            "memory-summary-interval",
            "Summary interval (turns)",
            default=DEFAULT_SUMMARY_INTERVAL,
            minimum=MIN_SUMMARY_INTERVAL,
        ),
        _option(
            "memory-summary-max",
            "Max summary chars",
            default=max_chars_default,
            minimum=MIN_MAX_SUMMARY_CHARS,
            maximum=MAX_MAX_SUMMARY_CHARS,
        ),
        _option(
            "memory-summary-tail",
            "Detail tail after summary",
            default=tail_default,
            minimum=MIN_SUMMARY_TAIL,
        ),
    ]


def _affinity_3_entry() -> dict[str, Any]:
    """Affinity 3 (only on engines that have it)."""
    from campaign_rpg_engine.memory_modules.affinity_3 import module as a3

    return {
        "id": "affinity_3",
        "label": a3.AFFINITY3_DISPLAY_NAME,
        "description": (
            "For important characters in long games: keeps everything in a notebook, "
            "files the moments that matter as memories in the background, and puts only "
            "what fits the moment on the desk (the memory part of the prompt), within "
            "the desk size"
        ),
        "options": [
            _option(
                "memory-desk-budget",
                "Desk size (tokens)",
                default=a3.DEFAULT_DESK_BUDGET,
                minimum=a3.MIN_DESK_BUDGET,
                maximum=a3.MAX_DESK_BUDGET,
            ),
            _option(
                "memory-writer-interval",
                "File memories every N own turns",
                default=a3.DEFAULT_WRITER_INTERVAL,
                minimum=a3.MIN_WRITER_INTERVAL,
                maximum=a3.MAX_WRITER_INTERVAL,
            ),
            _option(
                "memory-writer-trigger",
                "Or sooner, after this many unfiled tokens",
                default=a3.DEFAULT_WRITER_TRIGGER_TOKENS,
                minimum=a3.MIN_WRITER_TRIGGER_TOKENS,
                maximum=a3.MAX_WRITER_TRIGGER_TOKENS,
            ),
        ],
    }


def get_memory_modules_catalog() -> dict[str, Any]:
    """Structured catalog for create-agent memory module UI (built-ins only)."""
    modules: list[dict[str, Any]] = []
    for module_id in loaded_module_ids():
        if module_id == "recent_turns":
            modules.append(
                {
                    "id": module_id,
                    "label": "Recent turns",
                    "description": (
                        "Up to the last N own turns plus witnessed other-agent actions; "
                        "when full it trims to about two thirds of N at once (engine default)"
                    ),
                    "options": [
                        _option(
                            "memory-window",
                            "Turn window",
                            default=DEFAULT_WINDOW,
                            minimum=MIN_WINDOW,
                            maximum=MAX_WINDOW,
                        ),
                    ],
                }
            )
        elif module_id == "salient_turns":
            modules.append(
                {
                    "id": module_id,
                    "label": "Salient turns",
                    "description": (
                        "Salience-weighted retention; Memory section capped by character budget"
                    ),
                    "options": [
                        _option(
                            "memory-budget",
                            "Character budget",
                            default=DEFAULT_CHAR_BUDGET,
                            minimum=MIN_CHAR_BUDGET,
                            maximum=MAX_CHAR_BUDGET,
                        ),
                    ],
                }
            )
        elif module_id == "rolling_summary":
            modules.append(
                {
                    "id": module_id,
                    "label": "Rolling summary",
                    "description": (
                        "Verbatim recent turns plus periodic LLM summary consolidation"
                    ),
                    "options": _summary_options(),
                }
            )
        elif module_id == "affinity":
            modules.append(
                {
                    "id": module_id,
                    "label": "Affinity",
                    "description": (
                        "Relationships (-10…+10) plus rolling LLM summary; consolidates "
                        "affinity deltas from the same turn window as the chronicle"
                    ),
                    "options": _summary_options(),
                }
            )
        elif module_id == "affinity_2":
            modules.append(
                {
                    "id": module_id,
                    "label": AFFINITY2_DISPLAY_NAME,
                    "description": (
                        "Affinity with relationship lines only for agents you know, updates "
                        "only for agents who interacted with you, merged relationship "
                        "summaries, and detail capped by a character budget (trimmed in batches)"
                    ),
                    "options": [
                        _option(
                            "memory-budget",
                            "Detail character budget",
                            default=AFFINITY2_DEFAULT_CHAR_BUDGET,
                            minimum=MIN_CHAR_BUDGET,
                            maximum=MAX_CHAR_BUDGET,
                        ),
                        *_summary_options(
                            max_chars_default=AFFINITY2_DEFAULT_MAX_SUMMARY_CHARS,
                            tail_default=AFFINITY2_DEFAULT_SUMMARY_TAIL,
                        ),
                    ],
                }
            )

        elif module_id == "affinity_3":
            modules.append(_affinity_3_entry())

    for module in modules:
        module["hidden"] = module["id"] in HIDDEN_MEMORY_MODULE_IDS

    return {
        "ok": True,
        "default_id": default_module_id(),
        "modules": modules,
    }
