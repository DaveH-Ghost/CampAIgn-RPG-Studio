"""Auto: keep playing the round (Dave, Jan 1 2027).

While the GM has Auto on, the server plays turns one after another: every
character that hasn't acted this round (initiative order when initiative is
on), then the next round, and so on. On a player character who isn't busy it
waits; once that player sends their turn, it carries on. A busy player gets an
automatic "keep at it" turn. Asleep and inactive characters are skipped.

Auto turns off when the GM or a player presses Stop (force stop: no new turn
starts; a turn already running finishes), when two turns in a row fail, after
``MAX_AUTO_TURNS`` turns in one go, or when nobody can act. While it is playing,
other turn requests are refused so two turns never run at once.
"""

from __future__ import annotations

import threading
from typing import Any

MAX_AUTO_TURNS = 200
BUSY_KEEP_AT_IT = {"reasoning": "Keeps at it.", "action": "none"}

_lock = threading.Lock()
# on: the GM's toggle. playing: a turn loop is running right now.
_state: dict[str, Any] = {"on": False, "playing": False, "note": "", "turns": 0}


def auto_status() -> dict[str, Any]:
    with _lock:
        return dict(_state)


def auto_playing() -> bool:
    with _lock:
        return bool(_state["playing"])


def _publish() -> None:
    from backend.session_events import publish_session_changed

    publish_session_changed()


def start_auto() -> dict[str, Any]:
    with _lock:
        _state.update(on=True, note="", turns=0)
    _kick()
    return {"ok": True, "message": "Auto on.", **auto_status()}


def stop_auto(by: str = "GM") -> dict[str, Any]:
    with _lock:
        was = _state["on"]
        _state["on"] = False
        if was:
            _state["note"] = f"Stopped by {by}."
    _publish()
    return {"ok": True, "message": "Auto off.", **auto_status()}


def resume_auto() -> None:
    """After a player's turn: if Auto is on and waiting, carry on."""
    with _lock:
        if not _state["on"]:
            return
        _state["turns"] = 0
    _kick()


def _kick() -> None:
    with _lock:
        if _state["playing"] or not _state["on"]:
            return
        _state["playing"] = True
    threading.Thread(target=_loop, name="studio-auto", daemon=True).start()
    _publish()


def next_auto_agent(session) -> Any:
    """Who plays next: initiative's current actor, else the first active
    character that hasn't acted this round (all acted: the first one, which
    starts the next round)."""
    from backend.initiative import current_actor_id, initiative_enabled

    if initiative_enabled(session):
        actor = current_actor_id(session)
        return session.get_agent(actor) if actor else None
    acted = set(session.world_clock.acted_this_round)
    candidates = [
        agent for area in session.areas.values() for agent in area.agents if not agent.inactive
    ]
    for agent in candidates:
        if agent.id not in acted:
            return agent
    return candidates[0] if candidates else None


def _play_one(session) -> tuple[str, str]:
    """Play the next turn. Returns ("ok"|"failed"|"wait"|"off", note)."""
    from backend.turn_runner import run_llm_turn, run_manual_turn

    agent = next_auto_agent(session)
    if agent is None:
        return "off", "Nobody can act."
    if agent.is_player and not agent.busy:
        return "wait", f"Waiting for {agent.name}."
    if agent.is_player:
        result = run_manual_turn(session, dict(BUSY_KEEP_AT_IT), agent_id=agent.id)
    else:
        result = run_llm_turn(session, agent_id=agent.id)
    if result.get("ok"):
        return "ok", ""
    return "failed", str(result.get("message") or "Turn failed.")


def _loop() -> None:
    from backend.session_store import get_session_store

    failures = 0
    turn_off, note = False, ""
    try:
        while True:
            with _lock:
                if not _state["on"]:
                    break
                if _state["turns"] >= MAX_AUTO_TURNS:
                    turn_off, note = True, f"Stopped after {MAX_AUTO_TURNS} turns (safety limit)."
                    break
            outcome, why = _play_one(get_session_store().session)
            if outcome == "wait":
                note = why
                break
            if outcome == "off":
                turn_off, note = True, why
                break
            failures = failures + 1 if outcome == "failed" else 0
            if failures >= 2:
                turn_off, note = True, f"Stopped: two turns failed in a row ({why})."
                break
            with _lock:
                _state["turns"] += 1
                _state["note"] = ""
            _publish()
    except Exception as exc:  # never leave Auto stuck "playing"
        turn_off, note = True, f"Stopped: {exc}"
    with _lock:
        _state["playing"] = False
        if turn_off:
            _state["on"] = False
        if note and (turn_off or _state["on"]):
            _state["note"] = note
    _publish()
