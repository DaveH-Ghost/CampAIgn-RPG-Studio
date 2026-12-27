"""RPG conditions: tied-up agents cannot move; untie_agent frees them."""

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
    assert c.post("/api/plugins/rpg/enable").json()["ok"]
    return c


def _tie(agent):
    get_session().set_entity_private_data(
        agent.id, json.dumps({"rpg_conditions": {"restrained": True}})
    )


def _manual(client, agent, **turn):
    client.post("/api/active-agent", json={"name_or_id": agent.id})
    return client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {"reasoning": "test", "action": "none", **turn},
            "agent_id": agent.id,
        },
    ).json()


def test_tied_up_agent_cannot_move_but_can_speak(client):
    captive = create_agent(name="Mira", position=(2, 2), personality=".", is_player=True)
    _tie(captive)
    body = _manual(client, captive, move="0,0", say="Help!")
    assert body["ok"] is True, body
    assert "tied up and cannot move" in body["message"]
    assert get_session().get_agent(captive.id).position == (2, 2)


def test_free_agent_still_moves(client):
    hero = create_agent(name="Hero", position=(2, 2), personality=".", is_player=True)
    body = _manual(client, hero, move="0,0")
    assert body["ok"] is True, body
    assert get_session().get_agent(hero.id).position == (0, 0)


def test_untie_action_frees_captive_and_removes_ropes(client):
    from studio_plugin_rpg import conditions

    captive = create_agent(name="Mira", position=(2, 2), personality=".", is_player=True)
    _tie(captive)
    hero = create_agent(name="Hero", position=(1, 2), personality=".", is_player=True)
    ropes = create_object(name="Ropes", position=(2, 1), blocks_movement=False)
    add_object_action(
        ropes.id,
        ObjectAction(
            name="untie",
            range=1,
            result="You cut Mira free.",
            passive_result="{actor} cuts Mira free.",
            handler_id="untie_agent",
            handler_params={"agent": "", "remove_object": "yes"},
        ),
    )
    body = _manual(client, hero, action="interact", target=ropes.id, verb="untie")
    assert body["ok"] is True, body
    session = get_session()
    assert not conditions.is_restrained(session.get_agent(captive.id))
    assert session.find_object(ropes.id) is None
    moved = _manual(client, captive, move="0,0")
    assert session.get_agent(captive.id).position == (0, 0), moved


def test_condition_form_section_and_prompt_line(client):
    from studio_plugin_rpg.combat import prompt as combat_prompt

    captive = create_agent(name="Mira", position=(2, 2), personality=".")
    merged = client.post(
        "/api/entity-form-sections/merge",
        json={
            "kind": "agent",
            "private_data": "",
            "values": {"efs_rpg_condition_restrained": True},
        },
    ).json()
    assert json.loads(merged["private_data"]) == {"rpg_conditions": {"restrained": True}}
    get_session().set_entity_private_data(captive.id, merged["private_data"])
    text = combat_prompt.format_combat_prompt(get_session(), get_session().get_agent(captive.id))
    assert "you are tied up" in text
    assert "Until then you can move" not in text
    untied = client.post(
        "/api/entity-form-sections/merge",
        json={
            "kind": "agent",
            "private_data": merged["private_data"],
            "values": {"efs_rpg_condition_restrained": False},
        },
    ).json()
    assert untied["private_data"] == ""
