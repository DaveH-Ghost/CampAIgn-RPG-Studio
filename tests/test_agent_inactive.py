"""GM toggle for inactive (asleep) agents (Affinity 3 step 0d)."""

from __future__ import annotations

import pytest
from backend.agent_inactive_api import ENGINE_TOO_OLD, engine_supports_inactive
from backend.app import create_app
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


def _needs_engine_support() -> None:
    if not engine_supports_inactive(get_session()):
        pytest.skip("Installed CampAIgn-RPG-Engine has no inactive agents yet.")


def _agents() -> tuple[str, str, str]:
    a = create_agent(name="Ann", position=(1, 1), personality="calm").id
    b = create_agent(name="Bob", position=(2, 2), personality="calm").id
    c = create_agent(name="Cid", position=(3, 3), personality="calm").id
    return a, b, c


def test_toggle_on_an_old_engine_explains_itself(client):
    if engine_supports_inactive(get_session()):
        pytest.skip("Installed engine supports inactive agents.")
    ann, _bob, _cid = _agents()
    body = client.post("/api/agent-inactive", json={"agent_id": ann, "inactive": True}).json()
    assert body == {"ok": False, "message": ENGINE_TOO_OLD}


def test_toggle_inactive_and_back(client):
    _needs_engine_support()
    ann, _bob, _cid = _agents()

    body = client.post("/api/agent-inactive", json={"agent_id": ann, "inactive": True}).json()
    assert body["ok"], body
    snap_agent = next(a for a in body["snapshot"]["agents"] if a["id"] == ann)
    assert snap_agent["inactive"] is True

    turn = client.post("/api/turn", json={"agent_id": ann}).json()
    assert turn["ok"] is False
    assert "inactive" in turn["message"]
    assert "prompt" not in turn  # refused before any prompt or AI call

    get_session().emit_area_event("While Ann slept.")  # same turn she fell asleep
    get_session().session_turn += 1
    get_session().emit_area_event("A crow lands.")

    body = client.post("/api/agent-inactive", json={"agent_id": ann, "inactive": False}).json()
    assert body["ok"], body
    assert "Caught up on 1 recent event" in body["message"]
    snap_agent = next(a for a in body["snapshot"]["agents"] if a["id"] == ann)
    assert snap_agent["inactive"] is False


def test_toggle_unknown_agent_fails(client):
    _needs_engine_support()
    body = client.post("/api/agent-inactive", json={"agent_id": "nobody", "inactive": True}).json()
    assert body["ok"] is False


def test_initiative_skips_inactive_agents(client):
    ann, bob, cid = _agents()
    client.put("/api/initiative", json={"enabled": True, "order": [ann, bob, cid]})
    get_session().get_agent(bob).inactive = True

    state = client.post("/api/initiative/next").json()["initiative"]
    assert state["current_agent_id"] == cid
    assert state["round"] == 1
    state = client.post("/api/initiative/next").json()["initiative"]
    assert state["current_agent_id"] == ann
    assert state["round"] == 2


def test_initiative_with_everyone_inactive_moves_one_slot(client):
    ann, bob, cid = _agents()
    client.put("/api/initiative", json={"enabled": True, "order": [ann, bob, cid]})
    for agent_id in (ann, bob, cid):
        get_session().get_agent(agent_id).inactive = True
    state = client.post("/api/initiative/next").json()["initiative"]
    assert state["current_agent_id"] == bob
    assert state["round"] == 1


def test_making_the_current_actor_inactive_moves_initiative_on(client):
    _needs_engine_support()
    ann, bob, cid = _agents()
    client.put("/api/initiative", json={"enabled": True, "order": [ann, bob, cid]})
    body = client.post("/api/agent-inactive", json={"agent_id": ann, "inactive": True}).json()
    assert body["ok"], body
    state = client.get("/api/initiative").json()["initiative"]
    assert state["current_agent_id"] == bob
