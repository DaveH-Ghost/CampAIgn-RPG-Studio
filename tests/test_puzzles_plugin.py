"""Puzzles plugin: push, reset, floor plates, ice."""

from __future__ import annotations

from pathlib import Path

import pytest
from backend.plugin_registry import clear_plugin_registry_for_tests
from backend.plugin_upload import load_all_plugins
from campaign_rpg_engine import ObjectAction, clear_event_listeners_for_tests
from campaign_rpg_engine.actions.move import move as do_move
from campaign_rpg_engine.interaction_handlers.registry import run_interaction_handler
from campaign_rpg_engine.object import Object
from campaign_rpg_engine.session import Session
from reference_handlers import register_reference_handlers

_PLUGINS_DIR = Path(__file__).resolve().parent.parent / "plugins"


@pytest.fixture(autouse=True)
def _plugins():
    clear_plugin_registry_for_tests()
    clear_event_listeners_for_tests()
    register_reference_handlers()
    load_all_plugins(extra_dirs=[_PLUGINS_DIR])
    yield
    clear_plugin_registry_for_tests()
    clear_event_listeners_for_tests()


def _obj(oid, name, pos, *, blocks=True, actions=None, width=1, height=1):
    return Object(
        id=oid,
        name=name,
        description="",
        position=pos,
        passive_description=f"A {name.lower()}.",
        blocks_movement=blocks,
        width=width,
        height=height,
        actions=actions or {},
    )


def _act(name, handler, *, kind="interact", params=None, rng=1, halt=False):
    return ObjectAction(
        name=name,
        range=rng,
        result="ok",
        passive_result="",
        handler_id=handler,
        handler_params=params or {},
        kind=kind,
        halt_movement=halt,
    )


def _session():
    session = Session.from_default()
    for obj in list(session.area.get_objects()):
        session.area.remove_object(obj.id)
    agent = session.get_active_agent()
    agent.move_speed = 20
    return session, session.area, agent


def _use(session, area, agent, obj, name):
    return run_interaction_handler(session, area, agent, obj, obj.actions[name])


def test_push_moves_block_away_and_reset_puts_it_back():
    session, area, agent = _session()
    block = _obj("obj_block", "Block", (2, 1), actions={"push": _act("push", "puzzle_push")})
    lever = _obj(
        "obj_lever",
        "Lever",
        (0, 3),
        actions={"pull": _act("pull", "puzzle_reset", params={"start-at": "0,0"})},
    )
    area.add_object(block)
    area.add_object(lever)
    agent.position = (1, 1)
    assert _use(session, area, agent, block, "push") is None
    assert block.position == (3, 1)
    agent.position = (2, 2)  # below it now: diagonal, can't push
    assert "next to" in _use(session, area, agent, block, "push")
    agent.position = (3, 2)
    assert _use(session, area, agent, block, "push") is None
    assert block.position == (3, 0)
    agent.position = (3, 1)
    assert "in the way" in _use(session, area, agent, block, "push")  # edge of the map
    agent.position = (4, 4)
    assert _use(session, area, agent, lever, "pull") is None
    assert block.position == (2, 1) and agent.position == (0, 0)


def test_plate_holds_the_door_open_only_while_pressed():
    session, area, agent = _session()
    door = _obj("obj_door", "Stone Door", (4, 2))
    plate = _obj(
        "obj_plate",
        "Plate",
        (1, 2),
        blocks=False,
        actions={
            "press": _act(
                "press",
                "puzzle_plate",
                kind="trigger",
                rng=0,
                params={"door": "Stone Door", "open_text": "The door stands open."},
            )
        },
    )
    area.add_object(door)
    area.add_object(plate)
    # GM left the trigger defaults (range 1, halt): the plate fixes them itself.
    plate.actions["press"].range, plate.actions["press"].halt_movement = 1, True
    agent.position = (0, 0)
    do_move(agent, area=area, target="1,2", session=session, trigger_fired=set())
    assert agent.position == (1, 2)  # walked onto the plate, not stopped a tile early
    assert plate.actions["press"].range == 0 and plate.actions["press"].halt_movement is False
    from plugins.puzzles import update_plates

    update_plates(session, area)  # Studio runs this after every turn
    assert door.blocks_movement is False and door.passive_description == "The door stands open."
    assert any("Stone Door opens" in ev.text for ev in area.recent_events)
    agent.position = (0, 0)
    update_plates(session, area)
    assert door.blocks_movement is True
    # A pushed block on the plate holds it too.
    area.add_object(_obj("obj_block", "Block", (1, 2)))
    update_plates(session, area)
    assert door.blocks_movement is False


def test_ice_slides_until_blocked():
    pytest.importorskip("campaign_rpg_engine.triggers").__dict__.get(
        "last_step_from"
    ) or pytest.skip("engine too old for ice")
    session, area, agent = _session()
    ice = _obj(
        "obj_ice",
        "Ice",
        (1, 0),
        blocks=False,
        width=area.WIDTH - 1,
        height=area.HEIGHT,
        actions={"slip": _act("slip", "puzzle_ice", kind="trigger", rng=0, halt=True)},
    )
    area.add_object(ice)
    rock = _obj("obj_rock", "Rock", (3, 0))
    area.add_object(rock)
    agent.position = (0, 0)
    do_move(agent, area=area, target="1,0", session=session, trigger_fired=set())
    assert agent.position == (2, 0)  # slid until the rock
    agent.position = (0, 1)
    do_move(agent, area=area, target="1,1", session=session, trigger_fired=set())
    assert agent.position == (area.max_x, 1)  # slid to the edge


def test_gm_edit_command_moves_onto_a_plate():
    from backend.command_dispatch import dispatch_command
    from campaign_rpg_engine.events.registry import register_event_listener
    from plugins.puzzles import _update_for_agent

    session, area, agent = _session()
    register_event_listener("agent_edited", _update_for_agent, plugin_id="puzzles")
    area.add_object(_obj("obj_door", "Stone Door", (4, 2)))
    area.add_object(
        _obj(
            "obj_plate",
            "Plate",
            (1, 2),
            blocks=False,
            actions={
                "press": _act(
                    "press", "puzzle_plate", kind="trigger", rng=0, params={"door": "Stone Door"}
                )
            },
        )
    )
    result = dispatch_command(session, f"edit-agent {agent.id} pos 1,2")
    assert result.ok, result.message
    assert area.get_object_by_id("obj_door").blocks_movement is False


def _map_lines(session, area, agent) -> list[str]:
    """The live map, as the character's Current situation block shows it."""
    from campaign_rpg_engine.situation import render_current_situation

    text = render_current_situation(agent, area, session)
    lines = text.splitlines()
    return lines[lines.index(next(x for x in lines if x.startswith("Map (x"))) :] if text else []


def test_live_map_is_a_situation_line_and_the_description_never_changes():
    pytest.importorskip("campaign_rpg_engine.situation")  # newer engine only
    session, area, agent = _session()
    area.area_description = "A test room.\n[live map]"
    area.add_object(
        _obj("obj_block", "Block", (2, 1), actions={"push": _act("push", "puzzle_push")})
    )
    area.add_object(_obj("obj_door", "Big Door", (4, 1)))
    hidden = _obj("obj_trap", "Trap", (0, 0), blocks=False)
    hidden.hidden = True
    area.add_object(hidden)
    agent.position = (1, 1)
    block = area.get_object_by_id("obj_block")
    assert _use(session, area, agent, block, "push") is None  # block to (3, 1)

    # The description keeps the GM's text without the mark, and stays the same
    # (so the prompt cache above memory holds); the map is a situation line.
    assert area.area_description == "A test room."
    lines = _map_lines(session, area, agent)
    b = area.bounds
    rows = lines[1 : 1 + b.max_y - b.min_y + 1]
    me = agent.name[0].upper()
    assert rows[1].split()[:5] == [".", me, ".", "B", "D"]  # B is taken: Big Door gets D
    assert "B = Block" in lines[-1] and "D = Big Door" in lines[-1]
    assert f"{me} = {agent.name}" in lines[-1]
    assert "Trap" not in "\n".join(lines)  # hidden things stay off the map

    agent.position = (3, 2)
    assert _use(session, area, agent, block, "push") is None  # block north to (3, 0)
    assert area.area_description == "A test room."  # moves never touch it
    assert _map_lines(session, area, agent)[1].split()[3] == "B"

    # The GM edits the description: the new text is used from then on.
    area.area_description = "Renamed room. [live map]"
    assert _map_lines(session, area, agent)[1].split()[3] == "B"
    assert area.area_description == "Renamed room."


def test_a_room_without_the_mark_gets_no_map():
    pytest.importorskip("campaign_rpg_engine.situation")  # newer engine only
    session, area, agent = _session()
    area.area_description = "A plain room."
    assert _map_lines(session, area, agent) == []
    assert area.area_description == "A plain room."


def test_on_engine_2_0_2_the_map_is_drawn_into_the_description(monkeypatch):
    """No current-situation lines there: the old way (the mark becomes the grid)."""
    import sys

    plugin = next(m for m in list(sys.modules.values()) if getattr(m, "MAP_PROVIDER", None))
    monkeypatch.setattr(plugin, "register_situation_provider", None)
    session, area, agent = _session()
    area.area_description = "A test room.\n[live map]"
    area.add_object(
        _obj("obj_block", "Block", (2, 1), actions={"push": _act("push", "puzzle_push")})
    )
    agent.position = (1, 1)
    assert _use(session, area, agent, area.get_object_by_id("obj_block"), "push") is None
    assert area.area_description.startswith("A test room.\nMap (x 0-")
