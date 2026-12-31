"""Puzzles plugin: push blocks, reset a room, hold-down floor plates, sliding ice.

Everything is set up with ordinary objects and the action editor, no code:

- **Block**: a blocking object with an interact action (e.g. "push") using
  ``puzzle_push``. It moves one tile straight away from whoever pushes it.
- **Reset lever**: an interact action using ``puzzle_reset``. Pushed blocks go
  back where they started; with "Characters go to" set, everyone in the area
  goes back to the start too.
- **Floor plate**: a non-blocking object with a trigger action (range 0) using
  ``puzzle_plate`` and the door's name. The door is open only while someone (or
  a pushed block) stands on a plate for it.
- **Ice**: a non-blocking object (any size) with a trigger action (range 0,
  stop movement) using ``puzzle_ice``. Stepping onto it slides you on the same
  way until something blocks you or the ice ends.
- **Door to the next room**: the reference handler ``move_area`` already does it.

State (where pushed blocks started) lives in ``session.extensions["puzzles"]``.
"""

from __future__ import annotations

from typing import Any

from campaign_rpg_engine import object_footprint_tiles, parse_position
from campaign_rpg_engine.occupancy import is_tile_enterable

PLUGIN_ID = "puzzles"
PLUGIN_LABEL = "Puzzles"
PLUGIN_VERSION = "1"
PLUGIN_DESCRIPTION = (
    "Puzzle rooms: blocks that can be pushed, a reset lever, floor plates that hold a "
    "door open while someone stands on them, and ice that slides you along. "
    "Recommended: set Prompt coordinates to Full, since puzzles mean planning exact tiles."
)

PUSH, RESET, PLATE, ICE = "puzzle_push", "puzzle_reset", "puzzle_plate", "puzzle_ice"


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------


def _state(session) -> dict[str, Any]:
    return session.extensions.setdefault(PLUGIN_ID, {"home": {}})


def _area_id(session, area) -> str:
    for area_id, candidate in session.areas.items():
        if candidate is area:
            return area_id
    return ""


def _find_object(area, raw: str):
    wanted = (raw or "").strip()
    for other in area.get_objects():
        if other.id == wanted:
            return other
    for other in area.get_objects():
        if other.name.lower() == wanted.lower():
            return other
    return None


def _objects_with(area, handler_id: str):
    """(object, action) pairs in *area* whose enabled action uses *handler_id*."""
    for obj in area.get_objects():
        for action in obj.actions.values():
            if action.enabled and action.handler_id == handler_id:
                yield obj, action


def _on(obj, tile: tuple[int, int]) -> bool:
    return tile in object_footprint_tiles(obj)


def _on_ice(area, tile: tuple[int, int]) -> bool:
    return any(_on(obj, tile) for obj, _ in _objects_with(area, ICE))


def _agent_at(area, tile: tuple[int, int], except_id: str = ""):
    return next((a for a in area.get_agents() if a.position == tile and a.id != except_id), None)


def _block_can_enter(area, obj, tile: tuple[int, int]) -> bool:
    """A pushed block needs an open tile: in bounds, no person, nothing blocking."""
    if not area.is_valid_position(tile) or _agent_at(area, tile):
        return False
    return not any(
        other.blocks_movement and other.id != obj.id and _on(other, tile)
        for other in area.get_objects()
    )


def _agent_can_enter(area, agent, tile: tuple[int, int]) -> bool:
    """A sliding person stops before walls, blocking objects and other people."""
    return is_tile_enterable(area, tile, agent.id) and _agent_at(area, tile, agent.id) is None


def _sign(n: int) -> int:
    return (n > 0) - (n < 0)


# ----------------------------------------------------------------------
# Floor plates and their doors
# ----------------------------------------------------------------------


def update_plates(session, area) -> None:
    """Open each plate's door while a person or a block stands on one of its plates."""
    if area is None:
        return
    doors: dict[str, dict[str, Any]] = {}
    for plate, action in _objects_with(area, PLATE):
        door = _find_object(area, action.handler_params.get("door", ""))
        if door is None:
            continue
        tiles = set(object_footprint_tiles(plate))
        pressed = any(a.position in tiles for a in area.get_agents()) or any(
            other.blocks_movement
            and other.id != door.id
            and tiles & set(object_footprint_tiles(other))
            for other in area.get_objects()
        )
        entry = doors.setdefault(
            door.id, {"door": door, "pressed": False, "params": action.handler_params}
        )
        entry["pressed"] = entry["pressed"] or pressed
    for entry in doors.values():
        door, params = entry["door"], entry["params"]
        # Never shut a door on someone standing in the doorway.
        in_doorway = any(_on(door, a.position) for a in area.get_agents())
        should_block = not (entry["pressed"] or in_doorway)
        if door.blocks_movement == should_block:
            continue
        door.blocks_movement = should_block
        text = params.get("closed_text" if should_block else "open_text", "").strip()
        if text:
            door.passive_description = text
        text = f"{door.name} {'closes' if should_block else 'opens'}."
        try:
            session.emit_area_event(text, fact=True, about=[])
        except TypeError:  # engine 2.0.2 has no fact mark
            session.emit_area_event(text)


# ----------------------------------------------------------------------
# Live text map: put [live map] in a room's description
# ----------------------------------------------------------------------
# The map changes on every move. On engines with current-situation lines it is
# shown there, low in the prompt, and the room's description keeps the GM's text
# without the mark, so it never changes and the prompt cache above memory holds.
# Older engines (2.0.2) get the map drawn into the description instead.

MAP_MARK = "[live map]"
MAP_PROVIDER = "puzzle_map"

try:
    from campaign_rpg_engine.situation import register_situation_provider
except ImportError:  # engine 2.0.2: no current-situation lines
    register_situation_provider = None


def _symbols(names: list[str], used: set[str]) -> dict[str, str]:
    """One letter per name (a free word initial, else any free letter), same name = same letter."""
    out: dict[str, str] = {}
    for name in names:
        if name in out:
            continue
        initials = [w[0].upper() for w in name.split() if w[:1].isalnum()]
        letters = initials + [c.upper() for c in name if c.isalnum()] + list("123456789")
        pick = next((c for c in letters if c not in used), "?")
        used.add(pick)
        out[name] = pick
    return out


def render_map(area) -> str:
    """The room as a small grid: one letter per thing, people on top, . = open floor."""
    b = area.bounds
    xs, ys = range(b.min_x, b.max_x + 1), range(b.min_y, b.max_y + 1)
    grid = {(x, y): "." for x in xs for y in ys}
    objects = [o for o in area.get_objects() if not getattr(o, "hidden", False)]
    # Floor things first, then solid things, then people, so what's on top shows.
    objects.sort(key=lambda o: bool(o.blocks_movement))
    people = list(area.get_agents())
    used: set[str] = set()
    person_sym = _symbols([a.name for a in people], used)  # people pick first
    obj_sym = _symbols([o.name for o in objects], used)
    for obj in objects:
        for tile in object_footprint_tiles(obj):
            if tile in grid:
                grid[tile] = obj_sym[obj.name]
    for person in people:
        if person.position in grid:
            grid[person.position] = person_sym[person.name]
    rows = [" ".join(grid[(x, y)] for x in xs) for y in ys]
    legend = ", ".join(f"{sym} = {name}" for name, sym in {**obj_sym, **person_sym}.items())
    return (
        f"Map (x {b.min_x}-{b.max_x} left to right, y {b.min_y}-{b.max_y} top to bottom; "
        ". = open floor):\n" + "\n".join(rows) + "\n" + legend
    )


def update_map(session, area) -> None:
    """Redraw the map in this room's description, if it asks for one."""
    if session is None or area is None:
        return
    maps = _state(session).setdefault("maps", {})
    area_id = _area_id(session, area)
    desc = area.area_description or ""
    entry = maps.get(area_id)
    if entry and desc == entry["rendered"]:
        template = entry["template"]
    elif MAP_MARK in desc:
        template = desc  # new, or the GM edited the description
    else:
        maps.pop(area_id, None)
        return
    if register_situation_provider is not None:
        rendered = _without_mark(template)  # the map itself goes in the situation line
    else:
        rendered = template.replace(MAP_MARK, render_map(area))
    if area.area_description != rendered:
        area.area_description = rendered
    maps[area_id] = {"template": template, "rendered": rendered}


def _without_mark(template: str) -> str:
    """The GM's description with the mark taken out (and no blank line left behind)."""
    lines = [line.replace(MAP_MARK, "").rstrip() for line in template.split("\n")]
    kept = [line for line, raw in zip(lines, template.split("\n")) if line or MAP_MARK not in raw]
    return "\n".join(kept).rstrip()


def map_situation(session, agent, area) -> str | None:
    """Current-situation line: the live map of the agent's room, if it asks for one."""
    if session is None or area is None:
        return None
    area_id = _area_id(session, area)
    maps = _state(session).get("maps", {})
    if area_id not in maps and MAP_MARK not in (area.area_description or ""):
        return None
    update_map(session, area)  # takes in a GM edit; changes nothing otherwise
    return render_map(area)


def update_room(session, area) -> None:
    update_plates(session, area)
    update_map(session, area)


def update_all_maps(session, **_payload) -> None:
    """Redraw every room's map (someone may have left one room for another)."""
    if session is None:
        return
    maps = _state(session).get("maps", {})
    for area_id, area in session.areas.items():
        if area_id in maps or MAP_MARK in (area.area_description or ""):
            update_map(session, area)


def _update_for_agent(session, agent=None, **_payload) -> None:
    if session is None or agent is None:
        return
    update_plates(session, session.get_area_for_agent(agent))
    update_all_maps(session)


# ----------------------------------------------------------------------
# Handlers
# ----------------------------------------------------------------------


def puzzle_push(session, area, agent, obj, action) -> str | None:
    del action
    tiles = object_footprint_tiles(obj)
    # The pusher must stand right beside the block (not diagonally).
    dx = dy = 0
    for tx, ty in tiles:
        ax, ay = agent.position[0] - tx, agent.position[1] - ty
        if abs(ax) + abs(ay) == 1:
            dx, dy = -ax, -ay
            break
    if (dx, dy) == (0, 0):
        return f"Stand right next to {obj.name} (not at a corner) to push it."

    def moved(pos):
        return (pos[0] + dx, pos[1] + dy)

    def fits(pos) -> bool:
        width, height = getattr(obj, "width", 1) or 1, getattr(obj, "height", 1) or 1
        return all(
            _block_can_enter(area, obj, (pos[0] + i, pos[1] + j))
            for i in range(width)
            for j in range(height)
        )

    target = moved(obj.position)
    if not fits(target):
        return f"{obj.name} won't move that way; something is in the way."
    if session is not None:
        homes = _state(session)["home"].setdefault(_area_id(session, area), {})
        homes.setdefault(obj.id, list(obj.position))
    obj.position = target
    # A block pushed onto ice keeps sliding the same way.
    while _on_ice(area, obj.position) and fits(moved(obj.position)):
        obj.position = moved(obj.position)
    if session is not None:
        update_room(session, area)
    return None


def _free_tile_near(area, start: tuple[int, int], taken: set) -> tuple[int, int]:
    for radius in range(0, max(area.WIDTH, area.HEIGHT)):
        for x in range(start[0] - radius, start[0] + radius + 1):
            for y in range(start[1] - radius, start[1] + radius + 1):
                tile = (x, y)
                if tile in taken or not area.is_valid_position(tile):
                    continue
                if any(o.blocks_movement and _on(o, tile) for o in area.get_objects()):
                    continue
                return tile
    return start


def puzzle_reset(session, area, agent, obj, action) -> str | None:
    del agent, obj
    if session is None:
        return "Reset needs a session."
    homes = _state(session)["home"].pop(_area_id(session, area), {})
    for object_id, home in homes.items():
        block = area.get_object_by_id(object_id)
        if block is not None:
            block.position = (int(home[0]), int(home[1]))
    raw = (action.handler_params.get("start-at") or "").strip()
    if raw:
        start, err = parse_position(raw)
        if err:
            return err
        taken: set = set()
        for person in area.get_agents():
            tile = _free_tile_near(area, start, taken)
            person.position = tile
            taken.add(tile)
    update_room(session, area)
    return None


def puzzle_plate(session, area, agent, obj, action) -> str | None:
    del agent, action
    # A plate works only underfoot and never stops the walk (new triggers default
    # to range 1 and "halt movement"; the halt check runs right after this).
    for plate_action in obj.actions.values():
        if plate_action.handler_id == PLATE:
            plate_action.halt_movement = False
            plate_action.range = 0
    if session is not None:
        update_room(session, area)
    return None


def puzzle_ice(session, area, agent, obj, action) -> str | None:
    del action
    try:
        from campaign_rpg_engine.triggers import last_step_from
    except ImportError:  # engine 2.0.2 and older can't tell which way you came
        return None

    if not _on(obj, agent.position):
        return None
    # Ice always stops the walk where you land, so the slide isn't undone by the
    # rest of the planned path (the check runs right after this handler).
    for ice_action in obj.actions.values():
        if ice_action.handler_id == ICE:
            ice_action.halt_movement = True
            ice_action.range = 0
    came_from = last_step_from(agent)
    if came_from is None:
        return None
    step = (_sign(agent.position[0] - came_from[0]), _sign(agent.position[1] - came_from[1]))
    if step == (0, 0):
        return None
    while _on_ice(area, agent.position):
        nxt = (agent.position[0] + step[0], agent.position[1] + step[1])
        if not _agent_can_enter(area, agent, nxt):
            break
        agent.position = nxt
    if session is not None:
        update_room(session, area)
    return None


# ----------------------------------------------------------------------
# Settings shown in the action editor
# ----------------------------------------------------------------------


def _validate_reset(params: dict[str, str]) -> str | None:
    raw = (params.get("start-at") or "").strip()
    return parse_position(raw)[1] if raw else None


def _validate_plate(params: dict[str, str]) -> str | None:
    if not (params.get("door") or "").strip():
        return "puzzle_plate needs the door's name or id."
    return None


RESET_FIELDS = [
    {
        "name": "start-at",
        "label": "Characters go to (blank = only the blocks reset)",
        "type": "coord",
        "optional": True,
    },
]
PLATE_FIELDS = [
    {
        "name": "door",
        "label": "Door it holds open (name or id)",
        "type": "text",
        "required": True,
        "placeholder": "e.g. Stone Door",
    },
    {
        "name": "open_text",
        "label": "Door's look when open (optional)",
        "type": "textarea",
        "placeholder": "The stone door stands open.",
    },
    {
        "name": "closed_text",
        "label": "Door's look when closed (optional)",
        "type": "textarea",
        "placeholder": "A heavy stone door, shut tight.",
    },
]

PANEL = {
    "title": "Puzzles",
    "sections": [
        {
            "type": "text",
            "content": (
                "Block: give a blocking object an action (e.g. push) with handler puzzle_push. "
                "Reset lever: an action with puzzle_reset (set 'Characters go to' to send everyone "
                "back to the start). Floor plate: a non-blocking object with a trigger action, "
                "range 0, handler puzzle_plate, naming the door. Ice: a non-blocking object with "
                "a trigger action, range 0, stop movement, handler puzzle_ice. Doors to the next "
                "room: move_area. Live map: put [live map] in a room's description and characters "
                "there see a small grid of the room under Current situation, always up to date "
                "(on Engine 2.0.2 the grid replaces the mark in the description)."
            ),
        }
    ],
}


def register(ctx) -> None:
    if register_situation_provider is not None:
        register_situation_provider(MAP_PROVIDER, map_situation)
    ctx.register_handler(
        PUSH,
        puzzle_push,
        description="Push this block one tile straight away from the pusher (puzzle block)",
        summary_template="puzzle_push",
    )
    ctx.register_handler(
        RESET,
        puzzle_reset,
        description="Put pushed blocks back where they started, and optionally the characters (reset lever)",
        validate_params=_validate_reset,
        param_fields=RESET_FIELDS,
        summary_template="puzzle_reset {start-at}",
    )
    ctx.register_handler(
        PLATE,
        puzzle_plate,
        description="Floor plate: holds a door open while someone or a block stands on it (trigger, range 0)",
        validate_params=_validate_plate,
        param_fields=PLATE_FIELDS,
        summary_template="puzzle_plate → {door}",
    )
    ctx.register_handler(
        ICE,
        puzzle_ice,
        description="Ice: slides whoever steps on it until something blocks them (trigger, range 0)",
        summary_template="puzzle_ice",
    )
    ctx.on("agent_moved", _update_for_agent)
    ctx.on("agent_edited", _update_for_agent)
    for event in ("agent_created", "agent_removed", "object_created", "object_removed"):
        ctx.on(event, update_all_maps)
    ctx.register_after_turn(lambda session, agent: _update_for_agent(session, agent))
    ctx.set_panel(PANEL)
