"""stop_busy reference handler (Dave, Jan 1 2027): end timed actions early.

``who`` = ``me`` (default: whoever uses it) or ``everyone`` (everyone busy in the
area: a fire bell, last orders). What they were doing doesn't happen. The
action's own result and passive say what's going on. See
``campaign_rpg_engine.busy.stop_busy``.
"""

from __future__ import annotations

from campaign_rpg_engine.busy import stop_busy as end_busy

WHO = ("me", "everyone")


def validate_stop_busy_params(params: dict[str, str]) -> str | None:
    who = (params.get("who") or "me").strip().lower()
    if who not in WHO:
        return "stop_busy who must be me or everyone."
    return None


def stop_busy(session, area, agent, obj, action) -> str | None:
    del session, obj
    who = (action.handler_params.get("who") or "me").strip().lower()
    targets = [a for a in area.agents if a.busy] if who == "everyone" else [agent]
    for target in targets:
        end_busy(target, area)
    return None
