"""World clock routes and the player's time line."""

from __future__ import annotations

import pytest
from backend.app import create_app
from backend.player_view import build_player_view
from backend.session_store import reset_session_store
from fastapi.testclient import TestClient
from tests.world_helpers import create_agent, get_session


@pytest.fixture(autouse=True)
def _fresh_session_store():
    reset_session_store()
    yield
    reset_session_store()


@pytest.fixture
def client():
    return TestClient(create_app())


def test_clock_starts_off(client):
    data = client.get("/api/world-clock").json()
    assert data["ok"] is True
    assert data["world_clock"]["enabled"] is False


def test_gm_turns_the_clock_on_and_sets_the_time(client):
    response = client.put(
        "/api/world-clock",
        json={"enabled": True, "day": 2, "hour": 9, "minute": 40, "seconds_per_round": 360},
    )
    data = response.json()
    assert data["ok"] is True
    assert data["world_clock"]["text"] == "Day 2, 9:40 AM (morning)"
    assert data["snapshot"]["world_clock"]["seconds_per_round"] == 360
    assert get_session().world_clock.enabled


def test_gm_skips_ahead(client):
    client.put("/api/world-clock", json={"enabled": True, "day": 1, "hour": 22, "minute": 0})
    data = client.post("/api/world-clock/skip", json={"seconds": 9 * 3600}).json()
    assert data["ok"] is True
    assert data["world_clock"]["text"] == "Day 2, 7:00 AM (morning)"


@pytest.mark.parametrize(
    "body",
    [{"hour": 24}, {"minute": 60}, {"day": 0}, {"seconds_per_round": 0}],
)
def test_bad_values_are_refused(client, body):
    response = client.put("/api/world-clock", json=body)
    assert response.status_code == 422
    assert get_session().world_clock.enabled is False


def test_player_sees_the_time_only_when_the_clock_is_on(client):
    hero = create_agent(name="Hero", position=(1, 1), personality="brave", is_player=True).id
    session = get_session()
    assert build_player_view(session, hero)["world_clock"] is None
    client.put("/api/world-clock", json={"enabled": True, "day": 3, "hour": 19, "minute": 40})
    assert build_player_view(session, hero)["world_clock"] == "Day 3, 7:40 PM (evening)"


def test_turns_move_the_clock_and_undo_winds_it_back(client):
    hero = create_agent(name="Hero", position=(1, 1), personality="brave", is_player=True).id
    client.put(
        "/api/world-clock",
        json={"enabled": True, "day": 1, "hour": 8, "minute": 0, "seconds_per_round": 300},
    )
    turn = {"reasoning": "Wave.", "action": "emote", "target": None, "verb": "waves"}

    def play() -> dict:
        return client.post(
            "/api/turn/manual", json={"agent_id": hero, "compound_turn": turn}
        ).json()

    assert play()["ok"] is True
    assert play()["ok"] is True  # Hero again: round 2
    assert (
        client.get("/api/world-clock").json()["world_clock"]["text"] == "Day 1, 8:05 AM (morning)"
    )
    assert client.post("/api/turn/undo").json()["ok"] is True
    clock = client.get("/api/world-clock").json()["world_clock"]
    assert clock["text"] == "Day 1, 8:00 AM (morning)"
    assert clock["round"] == 1
