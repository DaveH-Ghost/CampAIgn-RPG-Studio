"""Group action rolls: group_check and group_contest (Jan 1, 2027)."""

import json
from pathlib import Path

import pytest
from backend.app import create_app
from backend.plugin_registry import clear_plugin_registry_for_tests
from backend.plugin_upload import load_all_plugins
from backend.session_store import reset_session_store
from campaign_rpg_engine import (
    ObjectAction,
    clear_event_listeners_for_tests,
    clear_turn_verbs_for_tests,
)
from campaign_rpg_engine.prompt_slots.registry import clear_prompt_slots_for_tests
from fastapi.testclient import TestClient
from reference_handlers import register_reference_handlers
from tests.world_helpers import add_object_action, create_agent, create_object, get_session

_PLUGINS_DIR = Path(__file__).resolve().parent.parent / "plugins"


@pytest.fixture(autouse=True)
def _fresh():
    reset_session_store()
    clear_plugin_registry_for_tests()
    clear_event_listeners_for_tests()
    clear_turn_verbs_for_tests()
    clear_prompt_slots_for_tests()
    register_reference_handlers()
    load_all_plugins(extra_dirs=[_PLUGINS_DIR])
    yield
    reset_session_store()
    clear_plugin_registry_for_tests()
    clear_event_listeners_for_tests()
    clear_turn_verbs_for_tests()
    clear_prompt_slots_for_tests()


@pytest.fixture
def client():
    c = TestClient(create_app())
    assert c.post("/api/plugins/rpg/enable").json()["ok"] is True
    return c


def _person(name, pos, **stats):
    agent = create_agent(name=name, position=pos, personality="x", is_player=True)
    payload = {"skills_plugin": {"stats": stats or {"STR": 10}, "skills": {}}}
    get_session().set_entity_private_data(agent.id, json.dumps(payload))
    return agent


def _use(client, agent, obj, verb):
    client.post("/api/active-agent", json={"name_or_id": agent.id})
    body = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "r",
                "action": "interact",
                "target": obj.id,
                "verb": verb,
            }
        },
    ).json()
    assert body["ok"], body
    return body["message"]


def _tree(dc: str):
    tree = create_object(name="Fallen Tree", position=(4, 2), passive_description="a pine")
    add_object_action(
        tree.id,
        ObjectAction(
            name="lift",
            range=1,
            people=2,
            handler_id="sequence",
            handler_params={
                "handler_1": "group_check",
                "1_stat": "STR",
                "1_dc": dc,
                "1_fail_result": "The tree shifts, then drops back ({total} against {dc_target}).",
                "handler_2": "untie_agent",
            },
            result="{actor} heave the tree off.",
            passive_result="{actor} heave the tree off.",
        ),
    )
    return tree


def _pin(victim):
    from studio_plugin_rpg.conditions import apply_condition, is_rooted

    apply_condition(get_session(), victim, "rooted", 0, untie=True)
    assert is_rooted(victim)


def test_team_lift_frees_the_pinned_person(client, monkeypatch):
    import studio_plugin_rpg.skills.dice as dice
    from studio_plugin_rpg.conditions import is_rooted

    monkeypatch.setattr(dice, "roll_d20", lambda rng=None: 12)
    bram = _person("Bram", (3, 1), STR=14)  # 12 + 2
    ivy = _person("Ivy", (3, 3), STR=12)  # 12 + 1
    holt = _person("Holt", (4, 3))
    tree = _tree(dc="27")  # 14 + 13 = 27
    _pin(holt)
    assert "waiting for 1 more" in _use(client, bram, tree, "lift")
    done = _use(client, ivy, tree, "lift")
    assert "Bram and Ivy heave the tree off." in done
    assert not is_rooted(holt)
    assert get_session().find_object(tree.id) is None


def test_team_lift_can_fail(client, monkeypatch):
    import studio_plugin_rpg.skills.dice as dice
    from studio_plugin_rpg.conditions import is_rooted

    monkeypatch.setattr(dice, "roll_d20", lambda rng=None: 5)
    bram = _person("Bram", (3, 1))
    ivy = _person("Ivy", (3, 3))
    holt = _person("Holt", (4, 3))
    tree = _tree(dc="25")
    _pin(holt)
    _use(client, bram, tree, "lift")
    failed = _use(client, ivy, tree, "lift")
    assert "The tree shifts, then drops back (10 against 25)." in failed
    assert is_rooted(holt) and get_session().find_object(tree.id) is not None


def test_darts_contest_highest_wins(client, monkeypatch):
    import studio_plugin_rpg.skills.dice as dice

    monkeypatch.setattr(dice, "roll_d20", lambda rng=None: 10)
    rurik = _person("Rurik", (0, 1), DEX=16)  # 13
    dagna = _person("Dagna", (0, 3), DEX=10)  # 10
    board = create_object(name="Dartboard", position=(0, 2), passive_description="cork")
    add_object_action(
        board.id,
        ObjectAction(
            name="play_darts",
            range=1,
            people=2,
            max_people=4,
            handler_id="group_contest",
            handler_params={"stat": "DEX"},
            result="",
            passive_result="",
        ),
    )
    _use(client, rurik, board, "play_darts")
    done = _use(client, dagna, board, "play_darts")
    assert "Rurik wins (Rurik 13, Dagna 10)." in done
