"""Chronicle memory editor routes (Jan 2 2027)."""

from __future__ import annotations

import pytest
from backend.app import create_app
from backend.session_store import reset_session_store
from fastapi.testclient import TestClient
from tests.world_helpers import create_agent, get_session


@pytest.fixture(autouse=True)
def _fresh_session_store(monkeypatch):
    monkeypatch.setattr("campaign_rpg_engine.llm.client.get_embeddings", lambda texts: None)
    reset_session_store()
    yield
    reset_session_store()


@pytest.fixture
def client():
    return TestClient(create_app())


def _chronicle_agent(name="Juno"):
    agent = create_agent(name=name, position=(1, 1), memory_module="chronicle")
    return agent


def test_other_memory_modules_say_they_have_no_editor(client):
    agent = create_agent(name="Pip", position=(2, 2), memory_module="recent_turns")
    data = client.get(f"/api/agents/{agent.id}/memory").json()
    assert data["ok"] and data["supported"] is False
    assert "no editor" in data["message"]
    add = client.post(f"/api/agents/{agent.id}/memory", json={"lines": ["x"]}).json()
    assert add["ok"] is False


def test_missing_agent(client):
    assert client.get("/api/agents/nobody/memory").json()["ok"] is False


def test_add_edit_and_remove_a_memory(client):
    juno = _chronicle_agent()
    data = client.post(
        f"/api/agents/{juno.id}/memory",
        json={
            "label": "Before the move, on Earth",
            "area": "Home",
            "lines": ["Dad got the job offer on the station."],
            "with_names": ["Marco"],
            "importance": 8,
        },
    ).json()
    assert data["ok"] and data["supported"]
    memory = data["memories"][0]
    assert memory["header"] == "Before the move, on Earth, Home (with Marco)"
    assert memory["gm"] and memory["hidden"] and memory["importance"] == 8
    uid = memory["uid"]
    data = client.put(
        f"/api/agents/{juno.id}/memory/{uid}",
        json={"lines": ["Dad got a new job."], "importance": 6},
    ).json()
    assert data["memories"][0]["lines"] == ["Dad got a new job."]
    assert data["memories"][0]["importance"] == 6
    bad = client.put(f"/api/agents/{juno.id}/memory/{uid}", json={"lines": [" "]}).json()
    assert bad["ok"] is False and "at least one line" in bad["message"]
    data = client.delete(f"/api/agents/{juno.id}/memory/{uid}").json()
    assert data["ok"] and data["memories"] == []
    gone = client.delete(f"/api/agents/{juno.id}/memory/{uid}").json()
    assert gone["ok"] is False


def test_an_on_desk_memory_shows_in_what_the_character_sees(client):
    juno = _chronicle_agent()
    data = client.post(
        f"/api/agents/{juno.id}/memory",
        json={
            "label": "Earlier today",
            "area": "Cafe",
            "lines": ["Bring the key."],
            "on_desk": True,
        },
    ).json()
    assert "desk" not in data  # edits never build the desk (no lookup, no embedding)
    client.post(
        f"/api/agents/{juno.id}/memory",
        json={"label": "Long ago", "area": "Farm", "lines": ["A secret."]},
    )
    desk = client.get(f"/api/agents/{juno.id}/memory", params={"desk": True}).json()["desk"]
    assert "Bring the key." in desk and "A secret." not in desk


def test_cards_and_the_people_and_places_to_pick_from(client):
    juno = _chronicle_agent()
    marco = create_agent(name="Marco", position=(3, 3), memory_module="chronicle")
    data = client.get(f"/api/agents/{juno.id}/memory").json()
    assert {"key": marco.id, "name": "Marco"} in data["people"]
    assert all(p["key"] != juno.id for p in data["people"])
    assert data["places"]
    data = client.put(
        f"/api/agents/{juno.id}/memory-cards",
        json={
            "key": marco.id,
            "name": "Marco",
            "score": 4,
            "summary": "Your dad.",
            "names": ["Dad"],
        },
    ).json()
    card = next(c for c in data["cards"] if c["key"] == marco.id)
    assert card == {
        "key": marco.id,
        "place": False,
        "name": "Marco",
        "score": 4,
        "summary": "Your dad.",
        "names": ["Dad"],
    }
    too_high = client.put(
        f"/api/agents/{juno.id}/memory-cards", json={"key": marco.id, "score": 11}
    )
    assert too_high.status_code == 422
    data = client.delete(f"/api/agents/{juno.id}/memory-cards", params={"key": marco.id}).json()
    assert data["ok"] and data["cards"] == []


def test_edits_are_saved_with_the_game(client):
    juno = _chronicle_agent()
    client.post(f"/api/agents/{juno.id}/memory", json={"label": "Long ago", "lines": ["Old."]})
    saved = get_session().to_save_dict()
    from campaign_rpg_engine import Session

    again = Session.from_snapshot(saved)
    module = again.get_agent(juno.id).memory.module
    assert module.rounds()[0].label == "Long ago"


def test_prompt_previews_are_not_recalls(client):
    juno = _chronicle_agent()
    module = get_session().get_agent(juno.id).memory.module
    client.post(f"/api/agents/{juno.id}/memory", json={"label": "Long ago", "lines": ["Old."]})
    module._scores = lambda rounds: [1.0] * len(rounds)  # every lookup finds it
    client.get("/api/prompt", params={"agent_id": juno.id})
    client.get("/api/prompt-blocks", params={"agent_id": juno.id})
    client.get("/api/prompt-slots", params={"agent_id": juno.id})
    client.get(f"/api/agents/{juno.id}/memory", params={"desk": True})
    assert module.rounds()[0].recalls == 0
    module.render(None)  # a real turn's desk still counts
    assert module.rounds()[0].recalls == 1
