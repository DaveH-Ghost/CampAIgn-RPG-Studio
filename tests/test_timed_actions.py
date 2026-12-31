"""Timed actions and sleep in Studio (Jan 1, 2027)."""

from __future__ import annotations

import pytest
from backend.app import create_app
from backend.session_store import reset_session_store
from campaign_rpg_engine.turn_verbs import registry
from fastapi.testclient import TestClient
from tests.world_helpers import create_agent, create_object, get_session


@pytest.fixture(autouse=True)
def _fresh_session_store():
    reset_session_store()
    yield
    reset_session_store()
    registry._REGISTRY.pop("wake", None)
    registry._REGISTRY.pop("stop", None)


@pytest.fixture
def client():
    return TestClient(create_app())


def _command(client, text: str) -> dict:
    body = client.post("/api/command", json={"line": text}).json()
    assert body.get("ok") is not False, body
    return body


def _manual(client, agent_id: str, **turn) -> dict:
    client.post("/api/active-agent", json={"name_or_id": agent_id})
    return client.post(
        "/api/turn/manual",
        json={"compound_turn": {"reasoning": "r", "action": "none", **turn}},
    ).json()


def test_rounds_from_the_editor_command_and_player_view_busy(client):
    hero = create_agent(name="Hero", position=(1, 1), personality="x", is_player=True)
    machine = create_object(name="Espresso Machine", position=(2, 1), passive_description="m")
    _command(
        client,
        f"edit-object {machine.id} add-action make_latte range 1 rounds 3 "
        'result "You hand over a latte." passive "{actor} finishes a latte."',
    )
    action = get_session().find_object(machine.id)[1].actions["make_latte"]
    assert action.rounds == 3
    started = _manual(client, hero.id, action="interact", target=machine.id, verb="make_latte")
    assert "it takes 3 rounds" in started["message"]

    seat = client.post("/api/seats", json={"agent_id": hero.id}).json()["token"]
    view = client.get("/api/player/view", headers={"Authorization": f"Bearer {seat}"}).json()
    assert view["busy"].startswith("You're busy: make latte (Espresso Machine), 2 more rounds")
    assert view["asleep"] is False


def test_sleep_handler_puts_to_sleep_and_others_can_wake(client):
    hero = create_agent(name="Hero", position=(1, 1), personality="x", is_player=True)
    pip = create_agent(name="Pip", position=(2, 2), personality="x", is_player=True)
    couch = create_object(name="Couch", position=(1, 2), passive_description="soft")
    _command(
        client,
        f"edit-object {couch.id} add-action nap range 1 handler sleep sleep_rounds 20 "
        'result "You lie down and drift off." passive "{actor} lies down for a nap."',
    )
    nap = get_session().find_object(couch.id)[1].actions["nap"]
    assert nap.handler_id == "sleep" and nap.handler_params == {"sleep_rounds": "20"}
    slept = _manual(client, hero.id, action="interact", target=couch.id, verb="nap")
    assert "drift off" in slept["message"]
    assert get_session().get_agent(hero.id).inactive

    seat = client.post("/api/seats", json={"agent_id": pip.id}).json()["token"]
    view = client.get("/api/player/view", headers={"Authorization": f"Bearer {seat}"}).json()
    assert next(a for a in view["agents"] if a["id"] == hero.id)["asleep"]
    assert "wake (asleep)" in view["passive_vision"]

    woke = _manual(client, pip.id, action="verb", verb="wake", target="Hero")
    assert "You wake Hero." in woke["message"]
    assert not get_session().get_agent(hero.id).inactive


def test_sleep_params_are_checked():
    from reference_handlers.handlers.sleep import next_time_of_day, validate_sleep_params

    assert validate_sleep_params({}) is not None
    assert validate_sleep_params({"sleep_rounds": "4", "until": "07:00"}) is not None
    assert validate_sleep_params({"until": "25:00"}) is not None
    assert validate_sleep_params({"until": "07:00"}) is None
    # 22:00 on day 1 -> 07:00 on day 2.
    assert next_time_of_day(22 * 3600, 7, 0) == 24 * 3600 + 7 * 3600


def test_stop_busy_handler_stops_everyone(client):
    from campaign_rpg_engine.turn_verbs import registry as verbs

    hero = create_agent(name="Hero", position=(1, 1), personality="x", is_player=True)
    pip = create_agent(name="Pip", position=(3, 1), personality="x", is_player=True)
    machine = create_object(name="Espresso Machine", position=(2, 1), passive_description="m")
    bell = create_object(name="Fire Bell", position=(1, 0), passive_description="b")
    _command(
        client,
        f'edit-object {machine.id} add-action brew range 1 rounds 4 result "Coffee." passive "x"',
    )
    _command(
        client,
        f"edit-object {bell.id} add-action ring range 1 handler stop_busy who everyone "
        'result "You ring the bell." passive "{actor} rings the fire bell!"',
    )
    _manual(client, hero.id, action="interact", target=machine.id, verb="brew")
    _manual(client, pip.id, action="interact", target=machine.id, verb="brew")
    rung = _manual(client, hero.id, action="interact", target=bell.id, verb="ring")
    verbs._REGISTRY.pop("stop", None)
    assert "You ring the bell." in rung["message"]
    session = get_session()
    assert session.get_agent(hero.id).busy is None
    assert session.get_agent(pip.id).busy is None
