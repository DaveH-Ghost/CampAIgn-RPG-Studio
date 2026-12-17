
"""Studio Settings: reasoning (LLM_REASONING) dropdown backend."""

import os
from pathlib import Path

import pytest
from backend.app import create_app
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]

_ENV = ("LLM_PROVIDER", "LLM_REASONING", "LLM_FORCE_JSON", "LOCAL_LLM_FORCE_JSON")


@pytest.fixture
def client(monkeypatch):
    for name in _ENV:
        monkeypatch.setenv(name, os.environ.get(name, ""))
        monkeypatch.delenv(name, raising=False)
    return TestClient(create_app())


def test_get_defaults_to_provider_default(client):
    data = client.get("/api/settings/llm").json()
    assert data["reasoning"] == "default"
    assert data["reasoning_modes"] == ["default", "off", "low", "medium", "high", "xhigh"]
    assert data["defaults"]["reasoning"] == "default"


@pytest.mark.parametrize("mode", ["default", "off", "low", "medium", "high", "xhigh"])
def test_put_sets_reasoning_in_memory(client, mode):
    resp = client.put("/api/settings/llm", json={"reasoning": mode})
    assert resp.status_code == 200
    assert resp.json()["reasoning"] == mode
    assert os.environ["LLM_REASONING"] == mode
    assert client.get("/api/settings/llm").json()["reasoning"] == mode


def test_put_accepts_none_alias_as_off(client):
    assert client.put("/api/settings/llm", json={"reasoning": "none"}).json()["reasoning"] == "off"


def test_get_reads_env(client, monkeypatch):
    monkeypatch.setenv("LLM_REASONING", "off")
    assert client.get("/api/settings/llm").json()["reasoning"] == "off"


def test_put_rejects_unknown_reasoning(client):
    data = client.put("/api/settings/llm", json={"reasoning": "bogus"}).json()
    assert data["ok"] is False
    assert "reasoning" in data["message"]
    assert client.get("/api/settings/llm").json()["reasoning"] == "default"


def test_put_without_reasoning_leaves_it_alone(client):
    client.put("/api/settings/llm", json={"reasoning": "off"})
    client.put("/api/settings/llm", json={"force_json": "json_schema"})
    assert client.get("/api/settings/llm").json()["reasoning"] == "off"


def test_settings_gui_has_reasoning_dropdown():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'id="settings-reasoning"' in html
    block = html.split('id="settings-reasoning"', 1)[1].split("</select>", 1)[0]
    for value, label in (
        ("default", "Provider default"),
        ("off", "Off"),
        ("low", "Low"),
        ("medium", "Medium"),
        ("high", "High"),
        ("xhigh", "Extra high"),
    ):
        plain = 'value="' + value + '">' + label + "</option>"
        selected = 'value="' + value + '" selected>' + label + "</option>"
        assert plain in block or selected in block
    assert 'value="default" selected' in block
    # Placed right after the Structured output control.
    assert html.index('id="settings-force-json"') < html.index('id="settings-reasoning"')
    js = (ROOT / "frontend" / "settings.js").read_text(encoding="utf-8")
    assert "reasoning" in js
    assert 'reasoningSelect?.value || "default"' in js
    api = (ROOT / "frontend" / "api" / "settings.js").read_text(encoding="utf-8")
    assert "body.reasoning = reasoning;" in api
