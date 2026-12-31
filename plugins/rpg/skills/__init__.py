"""Skills plugin — stats/skills in agent private_data and skill_check interacts."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

_PLUGIN_DIR = Path(__file__).resolve().parent


def _import_plugin_module(relative_name: str):
    qualified = f"studio_plugin_rpg.skills.{relative_name}"
    if qualified in sys.modules:
        return sys.modules[qualified]
    path = _PLUGIN_DIR / f"{relative_name}.py"
    spec = importlib.util.spec_from_file_location(qualified, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load skills plugin module {relative_name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[qualified] = module
    spec.loader.exec_module(module)
    return module


state = _import_plugin_module("state")
dice = _import_plugin_module("dice")
sheet = _import_plugin_module("sheet")
handlers = _import_plugin_module("handlers")
form_section = _import_plugin_module("form_section")
require = _import_plugin_module("require")
group_rolls = _import_plugin_module("group_rolls")

PLUGIN_ID = state.RPG_PLUGIN_ID
PLUGIN_LABEL = "Skills"
PLUGIN_VERSION = "1"
PLUGIN_DESCRIPTION = (
    "Agent stats (STR/DEX/CON/INT/WIS/CHA) and named skills in private_data. "
    "Attach handler skill_check to object actions for d20 checks "
    "(success uses action result/passive; fail uses fail_result/fail_passive params)."
)


def _format_prompt(session, agent_id: str) -> str:
    agent = session.get_agent(agent_id)
    if agent is None:
        return ""
    data = sheet.get_sheet(agent)
    # One line each: the AI needs every score, not one line per stat.
    scores = ", ".join(
        f"{name} {data['stats'][name]} ({dice.stat_modifier(data['stats'][name]):+d})"
        for name in dice.STAT_NAMES
    )
    lines = [f"Your abilities: {scores}"]
    skills = data["skills"]
    if skills:
        lines.append("Skills: " + ", ".join(f"{name} {skills[name]}" for name in sorted(skills)))
    else:
        lines.append("Skills: (none)")
    if data.get("parse_error"):
        lines.append(f"(Note: {data['parse_error']})")
    area = session.get_area_for_agent(agent)
    locked = require.locked_action_lines(session, agent, area) if area is not None else []
    if locked:
        lines.append(
            "Actions you cannot do yet (refused until you have the skill or item they need):"
        )
        lines.extend(locked)
    return "\n".join(lines)


def _prompt_slot(session, agent, area, ctx_prompt, options):
    del area, ctx_prompt, options
    if not state.plugin_enabled(session):
        return ""
    return _format_prompt(session, agent.id)


def _build_panel(session):
    agent = session.get_active_agent()
    if agent is None:
        return {
            "title": "Skills",
            "description": PLUGIN_DESCRIPTION,
            "sections": [
                {
                    "type": "text",
                    "content": "Pick an agent in the Active dropdown to see their scores.",
                }
            ],
        }
    data = sheet.get_sheet(agent)
    status = "" if data.get("initialized") else " (not set yet, so every score counts as 10)"
    sections: list[dict[str, Any]] = [
        {
            "type": "text",
            "content": f"Ability scores for {agent.name}{status}. The number in brackets is added to rolls.",
        },
        {
            "type": "key_value_list",
            "items": [
                {
                    "key": name,
                    "value": f"{data['stats'][name]} ({dice.stat_modifier(data['stats'][name]):+d})",
                }
                for name in dice.STAT_NAMES
            ],
        },
    ]
    if data["skills"]:
        sections.append(
            {
                "type": "key_value_list",
                "items": [
                    {"key": name, "value": str(level)}
                    for name, level in sorted(data["skills"].items())
                ],
            }
        )
    else:
        sections.append({"type": "text", "content": "No skills yet."})

    if data.get("parse_error"):
        sections.append({"type": "text", "content": str(data["parse_error"])})

    if not data.get("initialized") and not data.get("parse_error"):
        sections.append(
            {
                "type": "button",
                "id": "init_stats",
                "label": "Give this agent a stat sheet (all 10s)",
            }
        )

    sections.append(
        {
            "type": "text",
            "content": (
                "To change stats or skills: right-click the agent → Edit → "
                "Game stats (plugins) → Ability scores."
            ),
        }
    )
    sections.append(
        {
            "type": "text",
            "content": (
                "Skill checks on objects: Manage actions → handler skill_check. "
                "Pick a stat and a DC (10 easy, 15 medium, 20 hard). "
                "Pass uses the action's normal result; fail uses the fail text."
            ),
        }
    )
    return {
        "title": "Skills",
        "description": PLUGIN_DESCRIPTION,
        "sections": sections,
    }


def _init_stats_action(session, params: dict[str, Any]) -> dict[str, Any]:
    del params
    if not state.plugin_enabled(session):
        return {"ok": False, "message": "RPG plugin is not enabled."}
    agent = session.get_active_agent()
    if agent is None:
        return {"ok": False, "message": "No active agent."}
    return sheet.init_default_sheet(session, agent)


def register(ctx):
    ctx.register_handler(
        handlers.HANDLER_ID,
        handlers.skill_check,
        description="Roll d20 + ability against a difficulty, with pass and fail text",
        validate_params=handlers.validate_skill_check_params,
        param_fields=handlers.PARAM_FIELDS,
        summary_template=handlers.SUMMARY_TEMPLATE,
    )
    ctx.register_handler(
        require.HANDLER_ID,
        require.skill_require,
        description="Stop here unless the character has a skill level (e.g. barista 3)",
        validate_params=require.validate_params,
        param_fields=require.PARAM_FIELDS,
        summary_template=require.SUMMARY_TEMPLATE,
    )
    ctx.register_handler(
        group_rolls.CHECK_ID,
        group_rolls.group_check,
        description=(
            "Group action: everyone's rolls added up against a difficulty "
            "(lift a tree together); stops a sequence on a fail"
        ),
        validate_params=group_rolls.validate_check_params,
        param_fields=group_rolls.CHECK_FIELDS,
        summary_template=group_rolls.CHECK_SUMMARY,
    )
    ctx.register_handler(
        group_rolls.CONTEST_ID,
        group_rolls.group_contest,
        description="Group action: everyone rolls, highest wins (darts, arm wrestling)",
        validate_params=group_rolls.validate_contest_params,
        param_fields=group_rolls.CONTEST_FIELDS,
        summary_template=group_rolls.CONTEST_SUMMARY,
    )
    ctx.register_interact_template_vars(list(handlers.INTERACT_TEMPLATE_VARS))
    ctx.register_prompt_slot(
        "skills",
        _prompt_slot,
        description="Active agent stats and skills",
    )
    ctx.register_panel_action("init_stats", _init_stats_action)
    ctx.register_entity_form_section(
        "agent",
        form_section.SECTION_ID,
        form_section.build_abilities_section,
        private_key=state.PRIVATE_KEY,
        apply_values=form_section.apply_abilities_values,
    )
