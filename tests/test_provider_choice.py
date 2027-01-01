"""GM Settings provider menu (Dave, Jan 1 2027)."""

import pytest
from backend import provider_choice
from backend.app import create_app
from campaign_rpg_engine.llm import client
from fastapi.testclient import TestClient

ROWS = [
    {
        "tag": "pricey",
        "provider_name": "Pricey",
        "quantization": "fp8",
        "caches": True,
        "input": 1.0,
        "output": 2.0,
        "cache_read": 0.1,
        "uptime_1d": 99.0,
        "status": 0,
    },
    {
        "tag": "nocache",
        "provider_name": "NoCache",
        "quantization": "unknown",
        "caches": False,
        "input": 0.3,
        "output": 2.0,
        "cache_read": None,
        "uptime_1d": 100.0,
        "status": 0,
    },
]


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_MODEL", "test/model")
    monkeypatch.delenv("OPENROUTER_PROVIDER", raising=False)
    monkeypatch.setenv(provider_choice.CHOICES_ENV, str(tmp_path / "choices.json"))
    monkeypatch.setattr(
        provider_choice, "list_openrouter_endpoints", lambda model: [dict(r) for r in ROWS]
    )
    yield TestClient(create_app())
    client.set_openrouter_provider_order(None)


def test_cache_percent_only_reorders(api):
    high = api.get("/api/settings/provider?cache_percent=95").json()
    assert [r["tag"] for r in high["providers"]] == ["pricey", "nocache"]
    low = api.get("/api/settings/provider?cache_percent=0").json()
    assert [r["tag"] for r in low["providers"]] == ["nocache", "pricey"]
    assert low["choice"] == "" and client.get_openrouter_provider_order() == []


def test_choice_is_saved_per_model_and_keeps_fallbacks(api, monkeypatch):
    assert api.put("/api/settings/provider", json={"tag": "pricey"}).json()["ok"]
    assert client.build_provider_extra_body() == {
        "provider": {"order": ["pricey"], "allow_fallbacks": True}  # priciest: no backups
    }
    # Another model has no pick: OpenRouter chooses again.
    api.put("/api/settings/llm", json={"model": "other/model"})
    assert client.get_openrouter_provider_order() == []
    api.put("/api/settings/llm", json={"model": "test/model"})
    assert client.get_openrouter_provider_order() == ["pricey"]
    # Back to "Let OpenRouter choose".
    api.put("/api/settings/provider", json={"tag": ""})
    assert client.build_provider_extra_body() is None


def test_prices_are_per_million_tokens(api):
    menu = api.get("/api/settings/provider?cache_percent=50").json()
    pricey = next(r for r in menu["providers"] if r["tag"] == "pricey")
    assert pricey["blended_input"] == pytest.approx(0.55)
    nocache = next(r for r in menu["providers"] if r["tag"] == "nocache")
    assert nocache["blended_input"] == pytest.approx(0.3)


def test_pick_adds_the_next_two_cheapest_as_backups(api, monkeypatch):
    rows = [dict(ROWS[1], tag=f"p{n}", provider_name=f"P{n}", input=0.1 * n) for n in range(1, 6)]
    monkeypatch.setattr(provider_choice, "list_openrouter_endpoints", lambda model: rows)
    data = api.put("/api/settings/provider", json={"tag": "p2", "cache_percent": 40}).json()
    assert data["backups"] == ["p3", "p4"]
    assert client.get_openrouter_provider_order() == ["p2", "p3", "p4"]
    assert api.get("/api/settings/provider").json()["backups"] == ["p3", "p4"]
    api.put("/api/settings/provider", json={"tag": "p5"})
    assert client.get_openrouter_provider_order() == ["p5"]  # the priciest has no backups
    api.put("/api/settings/provider", json={"tag": ""})
    assert client.get_openrouter_provider_order() == []


def test_default_cache_percent_is_40(api):
    assert api.get("/api/settings/provider").json()["cache_percent"] == 40
