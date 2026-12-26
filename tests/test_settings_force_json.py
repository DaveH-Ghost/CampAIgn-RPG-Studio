
"""Studio Settings: structured-output (LLM_FORCE_JSON) dropdown backend."""

import os
from pathlib import Path

import pytest
from backend.app import create_app
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]

_ENV = (
    "LLM_PROVIDER",
    "LLM_FORCE_JSON",
    "LOCAL_LLM_FORCE_JSON",
    "LLM_CONCURRENT_CALLS",
)


@pytest.fixture
def client(monkeypatch):
    for name in _ENV:
        monkeypatch.setenv(name, os.environ.get(name, ""))
        monkeypatch.delenv(name, raising=False)
    return TestClient(create_app())


def test_get_defaults_to_auto(client):
    data = client.get("/api/settings/llm").json()
    assert data["force_json"] == "auto"
    assert data["force_json_modes"] == ["auto", "off", "json", "json_schema", "json_schema_static"]
    assert data["defaults"]["force_json"] == "auto"


def test_put_auto_keeps_auto(client):
    resp = client.put("/api/settings/llm", json={"force_json": "auto"})
    assert resp.status_code == 200
    assert resp.json()["force_json"] == "auto"
    assert client.get("/api/settings/llm").json()["force_json"] == "auto"


@pytest.mark.parametrize("mode", ["off", "json"])
def test_explicit_off_or_json_still_plain(client, mode):
    assert client.put("/api/settings/llm", json={"force_json": mode}).json()["force_json"] == mode
    assert client.get("/api/settings/llm").json()["force_json"] == mode


def test_legacy_alias_off_still_works(client, monkeypatch):
    monkeypatch.setenv("LOCAL_LLM_FORCE_JSON", "off")
    assert client.get("/api/settings/llm").json()["force_json"] == "off"


@pytest.mark.parametrize("mode", ["auto", "json", "json_schema", "json_schema_static", "off"])
def test_put_sets_mode_in_memory(client, mode):
    resp = client.put("/api/settings/llm", json={"force_json": mode})
    assert resp.status_code == 200
    assert resp.json()["force_json"] == mode
    assert os.environ["LLM_FORCE_JSON"] == mode
    assert client.get("/api/settings/llm").json()["force_json"] == mode


def test_put_accepts_aliases_and_returns_canonical(client):
    assert client.put("/api/settings/llm", json={"force_json": "static"}).json()["force_json"] == (
        "json_schema_static"
    )


def test_put_overrides_old_alias_env(client, monkeypatch):
    monkeypatch.setenv("LOCAL_LLM_FORCE_JSON", "json_schema")
    assert client.get("/api/settings/llm").json()["force_json"] == "json_schema"
    assert client.put("/api/settings/llm", json={"force_json": "off"}).json()["force_json"] == "off"


def test_put_rejects_unknown_mode(client):
    data = client.put("/api/settings/llm", json={"force_json": "bogus"}).json()
    assert data["ok"] is False
    assert "force_json" in data["message"]
    assert client.get("/api/settings/llm").json()["force_json"] == "auto"


def test_put_without_force_json_leaves_it_alone(client):
    client.put("/api/settings/llm", json={"force_json": "json_schema"})
    client.put("/api/settings/llm", json={"concurrent_llm_calls": True})
    assert client.get("/api/settings/llm").json()["force_json"] == "json_schema"


def test_settings_gui_has_structured_output_dropdown():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'id="settings-force-json"' in html
    for value, label in (
        ("auto", "Automatic (default)"),
        ("off", "Off (plain JSON mode)"),
        ("json", "JSON mode"),
        ("json_schema", "Locked schema (per-turn)"),
        ("json_schema_static", "Static schema"),
    ):
        plain = 'value="' + value + '">' + label + "</option>"
        selected = 'value="' + value + '" selected>' + label + "</option>"
        assert plain in html or selected in html
    js = (ROOT / "frontend" / "settings.js").read_text(encoding="utf-8")
    assert "force_json" in js
    html_select = html.split('id="settings-force-json"', 1)[1].split("</select>", 1)[0]
    assert 'value="auto" selected' in html_select
    assert '?? "auto"' in js
    assert 'forceJsonSelect?.value || "auto"' in js
    api = (ROOT / "frontend" / "api" / "settings.js").read_text(encoding="utf-8")
    assert "body.force_json = force_json;" in api
