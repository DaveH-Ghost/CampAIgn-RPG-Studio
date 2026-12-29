"""GM memory window API (Affinity 3)."""

from __future__ import annotations

import pytest
from backend.app import create_app
from backend.session_store import reset_session_store
from campaign_rpg_engine import loaded_module_ids
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(
    "affinity_3" not in loaded_module_ids(), reason="engine without Affinity 3"
)


@pytest.fixture(autouse=True)
def _fresh_session_store():
    reset_session_store()
    yield
    reset_session_store()


@pytest.fixture
def client():
    return TestClient(create_app())


def _make(client, name: str, memory: str = "affinity_3", at: str = "1,1") -> str:
    line = f'create-agent name "{name}" personality "x" memory {memory} at {at}'
    data = client.post("/api/command", json={"line": line}).json()
    assert data["ok"] is True, data
    from backend.session_store import get_session_store

    return get_session_store().session.get_agent(name).id


def test_memory_window_reads_and_edits(client):
    sage = _make(client, "Sage")
    kai = _make(client, "Kai", memory="recent_turns", at="2,2")

    view = client.get("/api/agent-memory", params={"agent_id": sage}).json()
    assert view["ok"] is True and view["overview"]["memories"] == []

    added = client.post(
        "/api/agent-memory",
        json={
            "agent_id": sage,
            "op": "add",
            "text": "Kai is your older brother.",
            "kind": "did",
            "importance": 7,
            "about": ["Kai"],
        },
    ).json()
    assert added["ok"] is True, added
    memory = added["overview"]["memories"][0]
    assert memory["about"] == ["Kai"] and memory["importance"] == 7

    noted = client.post(
        "/api/agent-memory",
        json={"agent_id": sage, "op": "note", "person_id": kai, "note": "Fisherman."},
    ).json()
    assert noted["overview"]["people"][0]["note"] == "Fisherman."

    edited = client.post(
        "/api/agent-memory",
        json={
            "agent_id": sage,
            "op": "edit",
            "memory_id": memory["id"],
            "text": "Kai is your twin.",
        },
    ).json()
    active = [m for m in edited["overview"]["memories"] if m["status"] == "active"]
    assert [m["text"] for m in active] == ["Kai is your twin."]

    removed = client.post(
        "/api/agent-memory", json={"agent_id": sage, "op": "remove", "memory_id": active[0]["id"]}
    ).json()
    assert removed["ok"] is True
    assert all(m["status"] != "active" for m in removed["overview"]["memories"])

    # Saved with the game: the removal comes back after export and import.
    exported = client.get("/api/session/export").json()
    assert client.post("/api/session/import", json=exported).json()["ok"] is True
    again = client.get("/api/agent-memory", params={"agent_id": sage}).json()["overview"]
    assert all(m["status"] != "active" for m in again["memories"])
    assert again["people"][0]["note"] == "Fisherman."


def test_memory_window_refuses_other_modules_and_bad_edits(client):
    sage = _make(client, "Sage")
    kai = _make(client, "Kai", memory="recent_turns", at="2,2")
    data = client.get("/api/agent-memory", params={"agent_id": kai}).json()
    assert data["ok"] is False and "Affinity 3" in data["message"]
    assert client.get("/api/agent-memory", params={"agent_id": "nobody"}).json()["ok"] is False

    self_memory = client.post(
        "/api/agent-memory",
        json={"agent_id": sage, "op": "add", "text": "x", "kind": "did", "about": [sage]},
    ).json()
    assert self_memory["ok"] is False
    bad_kind = client.post(
        "/api/agent-memory",
        json={"agent_id": sage, "op": "add", "text": "x", "kind": "gossip"},
    ).json()
    assert bad_kind["ok"] is False
    missing = client.post(
        "/api/agent-memory", json={"agent_id": sage, "op": "remove", "memory_id": "m999"}
    ).json()
    assert missing["ok"] is False
