"""Say / shout / listen in Studio: player view, player turns and the AI retry."""

from __future__ import annotations

import pytest
from backend.app import create_app
from backend.session_store import reset_session_store
from campaign_rpg_engine import AgentCompoundTurn
from campaign_rpg_engine.llm.types import LLMResponse
from campaign_rpg_engine.speech import SAY_NEEDS_TARGET_NOTE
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


def _scene(client):
    hero = create_agent(name="Hero", position=(1, 1), personality="brave", is_player=True)
    pip = create_agent(name="Pip", position=(2, 2), personality="shy", is_player=False)
    token = client.post("/api/seats", json={"agent_id": hero.id}).json()["token"]
    return hero, pip, {"Authorization": f"Bearer {token}"}


def _view(client, headers):
    return client.get("/api/player/view", headers=headers).json()


def _player_turn(client, headers, **turn):
    payload = {"reasoning": "Player turn.", "action": "none", **turn}
    return client.post("/api/player/turn", headers=headers, json={"compound_turn": payload}).json()


def test_player_view_lists_people_and_defaults_to_last_spoken_to(client):
    hero, pip, headers = _scene(client)
    speech = _view(client, headers)["speech"]
    assert {"id": pip.id, "name": "Pip"} in speech["people"]
    assert speech["last_to"] == []
    assert speech["listenable"] == []
    assert "teasing" in speech["tone_words"]

    result = _player_turn(client, headers, say="Hi Pip.", to=[pip.id], tone=["friendly"])
    assert result["ok"], result
    assert _view(client, headers)["speech"]["last_to"] == [pip.id]
    pip_memory = pip.memory.render_prompt_block(pip, get_session().get_area_for_agent(pip))
    assert 'Hero says to you (friendly): "Hi Pip."' in pip_memory


def test_player_sees_listen_on_someone_talking(client):
    hero, pip, headers = _scene(client)
    other = create_agent(name="Ottilie", position=(3, 3), personality="x", is_player=False)
    get_session().run_compound_turn(
        AgentCompoundTurn(reasoning="r", action="none", say="Psst.", to=[other.id]),
        agent_id=pip.id,
    )
    view = _view(client, headers)
    assert view["speech"]["listenable"] == [
        {"id": pip.id, "name": "Pip", "talking": "talking to Ottilie"}
    ]
    assert "  - listen (talking to Ottilie)" in view["passive_vision"]

    result = _player_turn(client, headers, action="listen", target=pip.id)
    assert result["ok"], result
    texts = [step["result"] for step in result.get("steps") or []]
    assert any('Pip says to Ottilie: "Psst."' in text for text in texts), result


def test_ai_say_without_to_is_asked_again_with_a_note(client, monkeypatch):
    create_agent(name="Pip", position=(2, 2), personality="shy", is_player=False)
    session = get_session()
    npc_id = session.active_agent_id
    area = session.get_area_for_agent(session.get_agent(npc_id))
    other = next(a for a in area.agents if a.id != npc_id)
    prompts: list[str] = []

    def fake(prompt, **_kwargs):
        prompts.append(prompt)
        to = None if len(prompts) == 1 else [other.id]
        return LLMResponse(
            parsed=AgentCompoundTurn(reasoning="r", action="none", say="Hello.", to=to),
            raw_response="{}",
            prompt_tokens=100,
            completion_tokens=10,
            total_tokens=110,
        )

    monkeypatch.setattr("backend.turn_runner.get_compound_turn", fake)
    data = client.post("/api/turn", json={"agent_id": npc_id}).json()
    assert data["ok"], data
    assert len(prompts) == 2
    assert prompts[1].endswith(SAY_NEEDS_TARGET_NOTE)
    assert data["prompt"] == prompts[1]
    assert data["total_tokens"] == 220
    assert f'You said to {other.name}: "Hello."' in data["message"]
