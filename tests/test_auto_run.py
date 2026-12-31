"""Auto: keep playing the round (Jan 1, 2027)."""

from __future__ import annotations

import time

import pytest
from backend import auto_run
from backend.app import create_app
from backend.session_store import reset_session_store
from campaign_rpg_engine.llm.schemas import AgentCompoundTurn
from campaign_rpg_engine.llm.types import LLMResponse
from fastapi.testclient import TestClient
from tests.world_helpers import create_agent, get_session


@pytest.fixture(autouse=True)
def _fresh():
    reset_session_store()
    auto_run.stop_auto()
    auto_run._state.update(on=False, playing=False, note="", turns=0)
    yield
    auto_run.stop_auto()
    _wait_idle()
    reset_session_store()


@pytest.fixture
def client(monkeypatch):
    def fake_llm(_prompt, **_kw):
        return LLMResponse(parsed=AgentCompoundTurn(reasoning="r", action="none"))

    monkeypatch.setattr("backend.turn_runner.get_compound_turn", fake_llm)
    return TestClient(create_app())


def _wait_idle(timeout: float = 10.0) -> None:
    end = time.time() + timeout
    while auto_run.auto_playing() and time.time() < end:
        time.sleep(0.02)


def test_auto_plays_npcs_and_waits_for_the_player(client):
    session = get_session()
    npc = create_agent(name="Tessa", position=(3, 3), personality="x", is_player=False)
    hero = create_agent(name="Hero", position=(1, 3), personality="x", is_player=True)
    started = client.post("/api/auto/start").json()
    assert started["ok"] and started["on"]
    _wait_idle()
    status = client.get("/api/auto").json()
    acted = session.world_clock.acted_this_round
    assert npc.id in acted and hero.id not in acted
    assert status["on"] and not status["playing"]
    assert status["note"] == "Waiting for Hero."
    # The player's turn lets Auto carry on into the next round.
    client.post("/api/active-agent", json={"name_or_id": hero.id})
    played = client.post(
        "/api/turn/manual", json={"compound_turn": {"reasoning": "r", "action": "none"}}
    ).json()
    assert played["ok"], played
    _wait_idle()
    assert session.world_clock.round >= 2
    assert client.get("/api/auto").json()["note"] == "Waiting for Hero."


def test_stop_turns_auto_off_and_players_can_stop_it(client):
    hero = create_agent(name="Hero", position=(1, 3), personality="x", is_player=True)
    create_agent(name="Tessa", position=(3, 3), personality="x", is_player=False)
    client.post("/api/auto/start")
    _wait_idle()
    token = client.post("/api/seats", json={"agent_id": hero.id}).json()["token"]
    stopped = client.post(
        "/api/player/auto/stop", headers={"Authorization": f"Bearer {token}"}
    ).json()
    assert stopped["on"] is False and stopped["note"] == "Stopped by Hero."
    view = client.get("/api/player/view", headers={"Authorization": f"Bearer {token}"}).json()
    assert view["auto"]["on"] is False


def test_two_failures_in_a_row_turn_it_off(client, monkeypatch):
    create_agent(name="Tessa", position=(3, 3), personality="x", is_player=False)

    def broken(_prompt, **_kw):
        raise RuntimeError("model down")

    monkeypatch.setattr("backend.turn_runner.get_compound_turn", broken)
    client.post("/api/auto/start")
    _wait_idle()
    status = client.get("/api/auto").json()
    assert status["on"] is False and status["note"].startswith("Stopped")


def test_turns_are_refused_while_auto_plays(client, monkeypatch):
    monkeypatch.setattr(auto_run, "auto_playing", lambda: True)
    monkeypatch.setattr("backend.api.turn.auto_playing", lambda: True)
    refused = client.post("/api/turn", json={}).json()
    assert refused["ok"] is False and "Auto is playing" in refused["message"]
