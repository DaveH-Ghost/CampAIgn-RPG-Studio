"""Rolls for group actions (Dave, Jan 1 2027).

Used on an object action with ``people`` 2+ (engine ``campaign_rpg_engine.group``),
usually as the first step of a ``sequence``:

- ``group_check``: everyone taking part rolls d20 + ability (+ skill); the totals
  are added and compared with the difficulty. Pass: nothing here, so the next
  steps run (remove the tree, free the person) and the action's result is used.
  Fail: the fail text, and the sequence stops.
- ``group_contest``: everyone rolls; the highest wins (a tie at the top is rolled
  again). Everyone nearby hears the scores.
"""

from __future__ import annotations

import sys

from campaign_rpg_engine.action_outcome import ActionOutcome
from campaign_rpg_engine.group import actor_text, group_members

dice = sys.modules["studio_plugin_rpg.skills.dice"]
sheet = sys.modules["studio_plugin_rpg.skills.sheet"]
state = sys.modules["studio_plugin_rpg.skills.state"]

CHECK_ID = "group_check"
CONTEST_ID = "group_contest"
_MAX_TIE_ROLLS = 10

_STAT_FIELD = {
    "name": "stat",
    "label": "Stat",
    "type": "select",
    "required": True,
    "default": "STR",
    "options": [{"value": name, "label": name} for name in dice.STAT_NAMES],
}
_SKILL_FIELD = {
    "name": "skill",
    "label": "Skill (optional, e.g. athletics)",
    "type": "text",
    "placeholder": "Leave blank for bare stat",
}

CHECK_FIELDS = [
    _STAT_FIELD,
    {
        "name": "dc",
        "label": "Difficulty for everyone's rolls added up (2 people: about 25 is a coin flip)",
        "type": "number",
        "required": True,
        "default": "25",
    },
    _SKILL_FIELD,
    {
        "name": "fail_result",
        "label": "Fail text (blank = It isn't enough (total against difficulty).)",
        "type": "textarea",
        "placeholder": "The tree shifts, then drops back.",
        "template_vars": True,
    },
    {
        "name": "fail_passive",
        "label": "Fail text others see (blank = {actor} try, but it isn't enough.)",
        "type": "textarea",
        "template_vars": True,
    },
]
CONTEST_FIELDS = [_STAT_FIELD, _SKILL_FIELD]

CHECK_SUMMARY = "group_check {stat} DC {dc}"
CONTEST_SUMMARY = "group_contest {stat}"


def _stat_error(params: dict[str, str], handler: str) -> str | None:
    stat = dice.canonical_stat_name(str(params.get("stat", "")).strip())
    if stat not in dice.STAT_NAMES:
        return f"{handler} needs a stat ({', '.join(dice.STAT_NAMES)})."
    return None


def validate_check_params(params: dict[str, str]) -> str | None:
    err = _stat_error(params, CHECK_ID)
    if err:
        return err
    try:
        int(params.get("dc", ""))
    except (TypeError, ValueError):
        return "group_check needs a whole-number dc."
    return None


def validate_contest_params(params: dict[str, str]) -> str | None:
    return _stat_error(params, CONTEST_ID)


def _roll(member, params: dict[str, str]) -> int:
    data = sheet.get_sheet(member)
    out = dice.resolve_check(
        stats=data["stats"],
        skills=data["skills"],
        stat=str(params["stat"]),
        skill=str(params.get("skill", "")).strip() or None,
        dc=0,
    )
    return int(out["total"])


def _fill(text: str, agent, obj, extra: dict[str, str]) -> str:
    text = text.replace("{actor}", actor_text(agent)).replace("{object}", obj.name)
    for key, value in extra.items():
        text = text.replace("{" + key + "}", value)
    return text


def group_check(session, area, agent, obj, action) -> ActionOutcome | str | None:
    del area
    if session is None or not state.plugin_enabled(session):
        return "RPG plugin is not enabled."
    params = dict(action.handler_params or {})
    err = validate_check_params(params)
    if err:
        return err
    total = sum(_roll(member, params) for member in group_members(agent))
    dc = int(params["dc"])
    if total >= dc:
        return None
    extra = {"total": str(total), "dc_target": str(dc)}
    fail = str(params.get("fail_result") or "").strip() or (
        f"It isn't enough ({total} against {dc})."
    )
    passive = str(params.get("fail_passive") or "").strip() or "{actor} try, but it isn't enough."
    return ActionOutcome(
        result=_fill(fail, agent, obj, extra),
        passive_result=_fill(passive, agent, obj, extra),
    )


def group_contest(session, area, agent, obj, action) -> ActionOutcome | str | None:
    del area
    if session is None or not state.plugin_enabled(session):
        return "RPG plugin is not enabled."
    params = dict(action.handler_params or {})
    err = validate_contest_params(params)
    if err:
        return err
    members = group_members(agent)
    if len(members) < 2:
        return ActionOutcome(
            result="You play alone; nobody took you on.",
            passive_result=f"{agent.name} plays alone.",
        )
    scores = {member.id: _roll(member, params) for member in members}
    tied = [m for m in members if scores[m.id] == max(scores.values())]
    tries = 0
    while len(tied) > 1 and tries < _MAX_TIE_ROLLS:
        rerolls = {m.id: _roll(m, params) for m in tied}
        tied = [m for m in tied if rerolls[m.id] == max(rerolls.values())]
        tries += 1
    winner = tied[0]
    order = sorted(members, key=lambda m: (m.id != winner.id, -scores[m.id]))
    board = ", ".join(f"{m.name} {scores[m.id]}" for m in order)
    passive = f"{winner.name} wins at the {obj.name} ({board})."
    if winner.id == agent.id:
        result = f"You win ({board})."
    else:
        result = f"{winner.name} wins ({board})."
    return ActionOutcome(result=result, passive_result=passive)
