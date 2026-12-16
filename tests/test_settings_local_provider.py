"""Studio LLM settings with the engine's local provider (2.0 dev)."""

import os

import pytest
from backend.app import create_app
from fastapi.testclient import TestClient

_ENV = (
    "LLM_PROVIDER",
    "OPENROUTER_API_KEY",
    "OPENROUTER_MODEL",
    "FEATHERLESS_API_KEY",
    "FEATHERLESS_MODEL",
    "LOCAL_LLM_API_KEY",
    "LOCAL_LLM_MODEL",
    "LOCAL_LLM_BASE_URL",
)


@pytest.fixture
def client(monkeypatch):
    # monkeypatch restores the process env afterwards, so settings changes
    # made through the API do not leak into other tests.
    for name in _ENV:
        monkeypatch.setenv(name, os.environ.get(name, ""))
        monkeypatch.delenv(name, raising=False)
    return TestClient(create_app())


def test_put_local_provider_sets_local_model_env(client):
    resp = client.put(
        "/api/settings/llm",
        json={"provider": "local", "model": "qwen2.5:7b"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["provider"] == "local"
    assert data["model"] == "qwen2.5:7b"
    assert os.environ["LOCAL_LLM_MODEL"] == "qwen2.5:7b"
    assert "OPENROUTER_MODEL" not in os.environ
    # No API key needed for local.
    assert data["key_configured"] is True


def test_put_local_provider_optional_key(client):
    data = client.put(
        "/api/settings/llm",
        json={"provider": "local", "api_key": "abc"},
    ).json()
    assert data["ok"] is True
    assert os.environ["LOCAL_LLM_API_KEY"] == "abc"
    assert "api_key" not in data


def test_get_local_settings_without_model_does_not_error(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "local")
    resp = client.get("/api/settings/llm")
    assert resp.status_code == 200
    data = resp.json()
    assert data["provider"] == "local"
    assert data["model"] == ""


def test_ollama_alias_reports_local(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LOCAL_LLM_MODEL", "llama3.2")
    data = client.get("/api/settings/llm").json()
    assert data["provider"] == "local"
    assert data["model"] == "llama3.2"


def test_unknown_provider_rejected(client):
    data = client.put("/api/settings/llm", json={"provider": "bogus"}).json()
    assert data["ok"] is False
    assert "local" in data["message"]
