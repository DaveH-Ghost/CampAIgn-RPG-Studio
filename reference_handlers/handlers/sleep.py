"""sleep reference handler (Dave, Jan 1 2027): lie down on a bed or couch.

The agent sleeps (inactive, no turns) for ``sleep_rounds`` rounds, or until the clock
reads ``until`` (HH:MM, the next time it comes round; needs the world clock on).
Others can wake it with the ``wake`` verb. See ``campaign_rpg_engine.sleep``.
"""

from __future__ import annotations

from campaign_rpg_engine.sleep import put_to_sleep
from campaign_rpg_engine.world_clock import SECONDS_PER_DAY


def _parse_until(text: str) -> tuple[int, int] | None:
    parts = text.strip().split(":")
    if len(parts) != 2 or not all(p.strip().isdigit() for p in parts):
        return None
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def validate_sleep_params(params: dict[str, str]) -> str | None:
    rounds = params.get("sleep_rounds", "").strip()
    until = params.get("until", "").strip()
    if bool(rounds) == bool(until):
        return "sleep needs either sleep_rounds N or until HH:MM (one of them)."
    if rounds and (not rounds.isdigit() or int(rounds) < 1):
        return "sleep_rounds must be a whole number, 1 or more."
    if until and _parse_until(until) is None:
        return "sleep until must be a time like 07:00."
    return None


def next_time_of_day(now_seconds: int, hour: int, minute: int) -> int:
    """The next clock time reading HH:MM after *now_seconds* (tomorrow if passed)."""
    day_start = now_seconds - now_seconds % SECONDS_PER_DAY
    target = day_start + hour * 3600 + minute * 60
    return target if target > now_seconds else target + SECONDS_PER_DAY


def sleep(session, area, agent, obj, action) -> str | None:
    del area, obj
    if session is None:
        return "sleep needs a session."
    params = action.handler_params
    until = _parse_until(params.get("until", ""))
    if until is not None:
        when = next_time_of_day(session.world_clock.seconds, *until)
        return put_to_sleep(session, agent, until_seconds=when)
    rounds = params.get("sleep_rounds", "").strip()
    return put_to_sleep(session, agent, rounds=int(rounds) if rounds.isdigit() else 1)
