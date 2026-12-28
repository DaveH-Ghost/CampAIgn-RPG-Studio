"""
In-memory Session holder for the campaign-rpg-studio demo (single-player, one process).

Single-session GM host: this module owns exactly one engine ``Session`` for the
lifetime of the server process, exposed as a lazy process singleton via
``get_session_store()``. There is no per-request or per-user isolation today --
every request operates on the same shared session. Multi-session support (keyed
stores, per-session lifecycles) is a deliberate future step and intentionally not
implemented here.
"""

from __future__ import annotations

import copy
import os
from collections import deque
from typing import Any

from campaign_rpg_engine import Area, Session, load_profile

from backend.snapshot_compat import studio_snapshot

_store: SessionStore | None = None

_DEV_STACK_ENV = "REALM_STUDIO_DEV_STACK"
_DEV_STACK_TILE = (3, 3)
_DEV_STACK_COUNT = 10
DEFAULT_UNDO_STEPS = 20
MAX_UNDO_STEPS = 50
_UNDO_STEPS_ENV = "CAMPAIGN_STUDIO_UNDO_STEPS"

# In-memory override (Settings). None = fall through to env / default.
_undo_steps_override: int | None = None


def _env_undo_steps() -> int:
    raw = (os.environ.get(_UNDO_STEPS_ENV) or "").strip()
    if not raw:
        return DEFAULT_UNDO_STEPS
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_UNDO_STEPS
    if value < 0 or value > MAX_UNDO_STEPS:
        return DEFAULT_UNDO_STEPS
    return value


def undo_steps() -> int:
    """How many turn undo checkpoints are kept (0 = undo off)."""
    if _undo_steps_override is not None:
        return _undo_steps_override
    return _env_undo_steps()


def _maybe_dev_stack_seed(session: Session) -> None:
    """
    Temporary dev helper: stack objects on one tile to test grid scrolling.

    Enable: REALM_STUDIO_DEV_STACK=1 uv run campaign-rpg-studio
    Remove when no longer needed for UI testing.
    """
    flag = os.environ.get(_DEV_STACK_ENV, "").strip().lower()
    if flag not in ("1", "true", "yes", "on"):
        return
    x, y = _DEV_STACK_TILE
    for i in range(1, _DEV_STACK_COUNT + 1):
        session.create_object(
            name=f"Stack{i}",
            passive_description=f"Stack test item {i}.",
            description=f"Dev stack object {i}.",
            position=(x, y),
        )


def _seed_studio_hall(session: Session) -> None:
    """Second empty area so the area dropdown is exercisable (V0.4.0c2)."""
    if "hall" not in session.areas:
        session.areas["hall"] = Area(
            area_description="A narrow stone hall with worn flagstones.",
        )


def _demo_agents_block_movement(session: Session) -> None:
    """
    The engine's demo Explorer does not block movement, so enemies could walk
    onto (and hide) it. Studio's own dialogs default to blocking; match that.
    """
    for area in session.areas.values():
        for agent in area.agents:
            agent.blocks_movement = True


class SessionStore:
    """Owns one engine ``Session`` for the lifetime of the server process."""

    def __init__(self) -> None:
        from reference_handlers import register_reference_handlers

        register_reference_handlers()
        profile = load_profile("default_compound")
        self._session = Session.from_profile(profile)
        _seed_studio_hall(self._session)
        _demo_agents_block_movement(self._session)
        _maybe_dev_stack_seed(self._session)
        self._undo_stack: deque[dict[str, Any]] = deque(maxlen=undo_steps())

    def export_session(self) -> dict:
        """Full save document for download."""
        return self._session.to_save_dict()

    def import_session(self, data: dict) -> None:
        """Replace the in-memory session from a save document."""
        from backend.plugins_api import on_session_imported

        self._session = Session.from_snapshot(data)
        on_session_imported(self._session)
        self.clear_undo()

    def capture_checkpoint(self) -> dict[str, Any]:
        """Full save-dict snapshot for turn undo.

        Deep-copied: the engine's save dict shares plugin extension dicts
        (inventory, combat, ...) with the live session, so without a copy a
        turn's in-place changes would leak into the checkpoint and Undo would
        not take them back.
        """
        return copy.deepcopy(self._session.to_save_dict())

    def push_undo(self, checkpoint: dict[str, Any]) -> None:
        """Record a pre-turn checkpoint after a successful turn."""
        self._undo_stack.append(checkpoint)

    def resize_undo(self, steps: int) -> None:
        """Change how many checkpoints are kept, keeping the newest ones."""
        self._undo_stack = deque(self._undo_stack, maxlen=steps)

    def clear_undo(self) -> None:
        """Drop all turn undo checkpoints."""
        self._undo_stack.clear()

    @property
    def undo_remaining(self) -> int:
        return len(self._undo_stack)

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    def undo_status(self) -> dict[str, Any]:
        return {
            "ok": True,
            "can_undo": self.can_undo,
            "undo_remaining": self.undo_remaining,
        }

    def undo_turn(self) -> dict[str, Any]:
        """Restore the most recent pre-turn checkpoint, if any."""
        if not self._undo_stack:
            return {
                "ok": False,
                "message": "Nothing to undo.",
                "can_undo": False,
                "undo_remaining": 0,
            }

        from backend.plugins_api import on_session_imported

        checkpoint = self._undo_stack.pop()
        self._session = Session.from_snapshot(checkpoint)
        on_session_imported(self._session)
        turn = self._session.session_turn
        return {
            "ok": True,
            "message": f"Undid last turn (restored to session turn {turn}).",
            "snapshot": studio_snapshot(self._session, include_private=True),
            "can_undo": self.can_undo,
            "undo_remaining": self.undo_remaining,
        }

    @property
    def session(self) -> Session:
        return self._session


def get_session_store() -> SessionStore:
    """Return the process-wide session store (lazy singleton)."""
    global _store
    if _store is None:
        _store = SessionStore()
    return _store


def get_undo_settings() -> dict[str, Any]:
    return {
        "ok": True,
        "undo_steps": undo_steps(),
        "undo_steps_default": DEFAULT_UNDO_STEPS,
        "undo_steps_max": MAX_UNDO_STEPS,
    }


def set_undo_steps(steps: int) -> dict[str, Any]:
    """Set the undo length for this process; trims the current stack to the newest."""
    global _undo_steps_override
    value = int(steps)
    if value < 0 or value > MAX_UNDO_STEPS:
        return {
            "ok": False,
            "message": f"Undo steps must be between 0 and {MAX_UNDO_STEPS} (0 = undo off).",
        }
    _undo_steps_override = value
    if _store is not None:
        _store.resize_undo(value)
    return get_undo_settings()


def reset_session_store() -> None:
    """Reset store (tests only)."""
    global _store, _undo_steps_override
    _undo_steps_override = None
    from backend.player_seats import reset_seats_for_tests
    from backend.session_events import reset_session_events_for_tests

    reset_seats_for_tests()
    reset_session_events_for_tests()
    _store = None
