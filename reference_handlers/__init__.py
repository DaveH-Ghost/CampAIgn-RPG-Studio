"""Reference interaction handlers for CLI, tests, and campaign-rpg-studio (V0.6.1).

Apps copy this pattern; they do not import behavior from campaign-rpg-studio.

Handler implementations live under ``handlers/`` (one module per handler).
"""

from __future__ import annotations

from campaign_rpg_engine import register_interaction_handler

from .handlers.delete_self import delete_self
from .handlers.move_area import move_area, validate_move_area_params
from .handlers.random_move_self import random_move_self
from .handlers.sequence import sequence, validate_sequence_params
from .handlers.set_action_enabled import (
    set_action_enabled,
    validate_set_action_enabled_params,
)
from .handlers.set_object_blocking import (
    set_object_blocking,
    validate_set_object_blocking_params,
)
from .handlers.set_object_text import set_object_text, validate_set_object_text_params
from .handlers.sleep import sleep, validate_sleep_params
from .handlers.spawn_from_template import (
    spawn_from_template,
    validate_spawn_from_template_params,
)
from .handlers.stop_busy import stop_busy, validate_stop_busy_params

__all__ = [
    "delete_self",
    "move_area",
    "random_move_self",
    "sequence",
    "set_action_enabled",
    "set_object_blocking",
    "set_object_text",
    "sleep",
    "spawn_from_template",
    "stop_busy",
    "register_reference_handlers",
]


STOP_BUSY_PARAM_FIELDS = [
    {
        "name": "who",
        "label": "Who stops",
        "type": "select",
        "default": "me",
        "options": [
            {"value": "me", "label": "Whoever uses it"},
            {"value": "everyone", "label": "Everyone busy in the area"},
        ],
    },
]

SLEEP_PARAM_FIELDS = [
    {
        "name": "sleep_rounds",
        "label": "Sleep for this many rounds (or use Until)",
        "type": "text",
        "placeholder": "e.g. 12",
    },
    {
        "name": "until",
        "label": "Or sleep until this clock time (needs the world clock on)",
        "type": "text",
        "placeholder": "07:00",
    },
]

MOVE_AREA_PARAM_FIELDS = [
    {
        "name": "dest-area",
        "label": "Destination area",
        "type": "area_id",
        "required": True,
    },
    {
        "name": "dest-at",
        "label": "Destination tile",
        "type": "coord",
        "required": True,
        "default": "0,0",
    },
]

SET_OBJECT_TEXT_PARAM_FIELDS = [
    {
        "name": "set_pdesc",
        "label": "New passive description",
        "type": "textarea",
        "placeholder": "Leave blank to keep; [none] or [empty] to clear",
    },
    {
        "name": "set_desc",
        "label": "New detailed description",
        "type": "textarea",
        "placeholder": "Leave blank to keep; [none] or [empty] to clear",
    },
]

SET_ACTION_ENABLED_PARAM_FIELDS = [
    {
        "name": "target",
        "label": "Action name (_self = this action)",
        "type": "text",
        "required": True,
        "default": "_self",
        "placeholder": "_self or another action name",
    },
    {
        "name": "enabled",
        "label": "Enabled",
        "type": "select",
        "required": True,
        "default": "false",
        "options": [
            {"value": "true", "label": "true (show)"},
            {"value": "false", "label": "false (hide)"},
        ],
    },
]

SET_OBJECT_BLOCKING_PARAM_FIELDS = [
    {
        "name": "blocks",
        "label": "Blocks movement",
        "type": "select",
        "required": True,
        "default": "no",
        "options": [
            {"value": "no", "label": "no (people can walk through: door opened)"},
            {"value": "yes", "label": "yes (blocks the way: door closed)"},
        ],
    },
    {
        "name": "object",
        "label": "Which object (blank = this one; or another object's name or id, e.g. a gate)",
        "type": "text",
        "placeholder": "blank = this object",
    },
]

SEQUENCE_PARAM_FIELDS = [
    {
        "name": f"handler_{i}",
        "label": f"Step {i}",
        "type": "handler_ref",
        "required": i == 1,
        "param_prefix": f"{i}_",
        "exclude_handlers": ["sequence"],
        "summary_key": str(i),
        # The form shows step 1 plus any filled steps, and an "Add step" button.
        "addable": True,
    }
    for i in range(1, 21)
]

SPAWN_FROM_TEMPLATE_PARAM_FIELDS = [
    {
        "name": "template_id",
        "label": "Object template",
        "type": "template_id",
        "required": True,
        "kind": "object",
    },
    {
        "name": "dest-area",
        "label": "Destination area (optional)",
        "type": "area_id",
        "optional": True,
        "empty_label": "(actor's area)",
    },
    {
        "name": "dest-at",
        "label": "Destination tile (optional)",
        "type": "text",
        "placeholder": "x,y — leave blank to spawn near the acting agent",
    },
]


def register_reference_handlers() -> None:
    """Register demo handlers idempotently (safe to call multiple times)."""
    register_interaction_handler(
        "sleep",
        sleep,
        description="Fall asleep for a while (bed, couch); others can wake you",
        validate_params=validate_sleep_params,
        param_fields=SLEEP_PARAM_FIELDS,
        summary_template="sleep → {sleep_rounds}{until}",
    )
    register_interaction_handler(
        "stop_busy",
        stop_busy,
        description="End timed actions early: yours, or everyone's in the area (a fire bell)",
        validate_params=validate_stop_busy_params,
        param_fields=STOP_BUSY_PARAM_FIELDS,
        summary_template="stop_busy {who}",
    )
    register_interaction_handler(
        "delete_self",
        delete_self,
        description="Remove this object (eat the apple, smash the vase)",
    )
    register_interaction_handler(
        "random_move_self",
        random_move_self,
        description="Send this object to a random spot (kick the ball)",
    )
    register_interaction_handler(
        "move_area",
        move_area,
        description="Take the agent to another area (doors, stairs, portals)",
        validate_params=validate_move_area_params,
        param_fields=MOVE_AREA_PARAM_FIELDS,
        summary_template="move_area → {dest-area} ({dest-at})",
    )
    register_interaction_handler(
        "set_object_text",
        set_object_text,
        description="Change how this object looks (the chest is now open)",
        validate_params=validate_set_object_text_params,
        param_fields=SET_OBJECT_TEXT_PARAM_FIELDS,
        summary_template="set_object_text",
    )
    register_interaction_handler(
        "set_action_enabled",
        set_action_enabled,
        description="Turn an action on this object on or off (unlock a door)",
        validate_params=validate_set_action_enabled_params,
        param_fields=SET_ACTION_ENABLED_PARAM_FIELDS,
        summary_template="set_action_enabled {target}={enabled}",
    )
    register_interaction_handler(
        "set_object_blocking",
        set_object_blocking,
        description="Let people walk through an object, or block them (open a cage door)",
        validate_params=validate_set_object_blocking_params,
        param_fields=SET_OBJECT_BLOCKING_PARAM_FIELDS,
        summary_template="set_object_blocking {blocks}",
    )
    register_interaction_handler(
        "sequence",
        sequence,
        description="Do several of these in a row",
        validate_params=validate_sequence_params,
        param_fields=SEQUENCE_PARAM_FIELDS,
        summary_template="sequence",
    )
    register_interaction_handler(
        "spawn_from_template",
        spawn_from_template,
        description="Make a new object appear from a saved template",
        validate_params=validate_spawn_from_template_params,
        param_fields=SPAWN_FROM_TEMPLATE_PARAM_FIELDS,
        summary_template="spawn_from_template {template_id}",
    )
