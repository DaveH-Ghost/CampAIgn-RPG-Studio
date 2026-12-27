"""Skills plugin integration tests."""

from pathlib import Path

import pytest
from backend.app import create_app
from backend.plugin_registry import clear_plugin_registry_for_tests
from backend.plugin_upload import load_all_plugins
from backend.session_store import reset_session_store
from campaign_rpg_engine import (
    ObjectAction,
    clear_event_listeners_for_tests,
    clear_turn_verbs_for_tests,
)
from campaign_rpg_engine.prompt_slots.registry import clear_prompt_slots_for_tests
from fastapi.testclient import TestClient
from reference_handlers import register_reference_handlers
from tests.world_helpers import add_object_action, create_agent, create_object, get_session

_PLUGINS_DIR = Path(__file__).resolve().parent.parent / "plugins"


@pytest.fixture(autouse=True)
def _fresh_skills_plugin_state():
    reset_session_store()
    clear_plugin_registry_for_tests()
    clear_event_listeners_for_tests()
    clear_turn_verbs_for_tests()
    clear_prompt_slots_for_tests()
    register_reference_handlers()
    load_all_plugins(extra_dirs=[_PLUGINS_DIR])
    yield
    reset_session_store()
    clear_plugin_registry_for_tests()
    clear_event_listeners_for_tests()
    clear_turn_verbs_for_tests()
    clear_prompt_slots_for_tests()


@pytest.fixture
def client():
    return TestClient(create_app())


def _enable_skills(client):
    response = client.post("/api/plugins/rpg/enable")
    assert response.status_code == 200
    assert response.json()["ok"] is True


def _setup_lock(*, dc: str = "15", skill: str | None = "lockpicking"):
    agent = create_agent(
        name="Thief",
        position=(0, 0),
        personality="Sneaky.",
        is_player=True,
    )
    lock = create_object(
        name="Chest Lock",
        position=(0, 1),
        passive_description="A sturdy lock.",
        blocks_movement=False,
    )
    params = {"stat": "DEX", "dc": dc}
    if skill:
        params["skill"] = skill
    params["fail_result"] = "The lock holds firm."
    params["fail_passive"] = "{actor} fails to pick the lock."
    add_object_action(
        lock.id,
        ObjectAction(
            name="pick_lock",
            range=1,
            handler_id="skill_check",
            handler_params=params,
            result="You pick the lock open.",
            passive_result="{actor} picks the lock.",
        ),
    )
    return agent, lock


def test_skills_plugin_in_catalog(client):
    response = client.get("/api/plugins")
    assert response.status_code == 200
    ids = {p["id"] for p in response.json()["plugins"]}
    assert "rpg" in ids


def test_defaults_all_tens_in_prompt(client):
    _enable_skills(client)
    agent = create_agent(name="Hero", position=(1, 1), personality=".", is_player=True)
    client.post("/api/active-agent", json={"name_or_id": agent.id})
    slots = client.get("/api/prompt-slots").json()["slots"]
    skills = next(item for item in slots if item["name"] == "skills")
    preview = skills["preview"]
    assert (
        "Your abilities: STR 10 (+0), DEX 10 (+0), CON 10 (+0), "
        "INT 10 (+0), WIS 10 (+0), CHA 10 (+0)"
    ) in preview
    assert "Skills: (none)" in preview


def test_skills_template_vars_merge_when_enabled(client):
    assert "raw_roll" not in {
        item["name"] for item in client.get("/api/interact-template-vars").json()["vars"]
    }
    _enable_skills(client)
    vars_list = client.get("/api/interact-template-vars").json()["vars"]
    by_name = {item["name"]: item for item in vars_list}
    assert by_name["actor"]["source"] == "core"
    for name in ("raw_roll", "roll_bonus", "modified_roll", "dc_target"):
        assert by_name[name]["source"] == "plugin"
        assert by_name[name]["plugin_id"] == "rpg"
        assert by_name[name]["placeholder"] == "{" + name + "}"


def test_skill_check_pass_substitutes_roll_vars(client, monkeypatch):
    _enable_skills(client)
    agent, lock = _setup_lock(dc="10")
    located = get_session().find_object(lock.id)
    assert located is not None
    _area_id, obj = located
    action = obj.actions["pick_lock"]
    action.result = "Rolled {raw_roll}{roll_bonus}={modified_roll} vs {dc_target}."
    action.passive_result = "{actor} totals {modified_roll}."
    import studio_plugin_rpg.skills.dice as skills_dice

    monkeypatch.setattr(skills_dice, "roll_d20", lambda rng=None: 15)

    client.post("/api/active-agent", json={"name_or_id": agent.id})
    response = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Pick it.",
                "action": "interact",
                "target": lock.id,
                "verb": "pick_lock",
            },
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert "Rolled 15+0=15 vs 10." in body["message"]
    live = get_session().get_agent(agent.id)
    assert live is not None
    assert "totals 15" in live.passive_result


def test_skill_check_pass_uses_success_templates(client, monkeypatch):
    _enable_skills(client)
    agent, lock = _setup_lock(dc="10")
    import studio_plugin_rpg.skills.dice as skills_dice

    monkeypatch.setattr(skills_dice, "roll_d20", lambda rng=None: 15)

    client.post("/api/active-agent", json={"name_or_id": agent.id})
    response = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Pick it.",
                "action": "interact",
                "target": lock.id,
                "verb": "pick_lock",
            },
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert "pick the lock open" in body["message"].lower()
    assert "lock holds" not in body["message"].lower()


def test_skill_check_fail_uses_fail_templates(client, monkeypatch):
    _enable_skills(client)
    agent, lock = _setup_lock(dc="20")
    import studio_plugin_rpg.skills.dice as skills_dice

    monkeypatch.setattr(skills_dice, "roll_d20", lambda rng=None: 2)

    client.post("/api/active-agent", json={"name_or_id": agent.id})
    response = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Try.",
                "action": "interact",
                "target": lock.id,
                "verb": "pick_lock",
            },
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert "lock holds firm" in body["message"].lower()
    session = get_session()
    live = session.get_agent(agent.id)
    assert live is not None
    assert "fails to pick the lock" in live.passive_result


def test_skill_bonus_applies(client, monkeypatch):
    _enable_skills(client)
    agent, lock = _setup_lock(dc="15", skill="lockpicking")
    import json

    import studio_plugin_rpg.skills.dice as skills_dice

    monkeypatch.setattr(skills_dice, "roll_d20", lambda rng=None: 10)
    payload = {
        "skills_plugin": {
            "stats": {"DEX": 10},
            "skills": {"lockpicking": 5},
        }
    }
    get_session().set_entity_private_data(agent.id, json.dumps(payload))

    client.post("/api/active-agent", json={"name_or_id": agent.id})
    response = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Boosted.",
                "action": "interact",
                "target": lock.id,
                "verb": "pick_lock",
            },
        },
    )
    assert response.status_code == 200
    # 10 + 0 + 5 = 15 vs DC 15
    assert "pick the lock open" in response.json()["message"].lower()


def test_panel_shows_active_agent_sheet(client):
    _enable_skills(client)
    agent = create_agent(name="Hero", position=(1, 1), personality=".", is_player=True)
    client.post("/api/active-agent", json={"name_or_id": agent.id})
    panel = client.get("/api/plugins/rpg/panel").json()
    assert panel["ok"] is True
    text = str(panel["panel"])
    assert "Hero" in text
    assert "STR" in text
    assert "Game stats" in text
    assert "init_stats" in text


def test_init_stats_writes_private_data(client):
    _enable_skills(client)
    agent = create_agent(name="Hero", position=(1, 1), personality=".", is_player=True)
    client.post("/api/active-agent", json={"name_or_id": agent.id})
    assert not (get_session().get_agent(agent.id).private_data or "").strip()

    init = client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "init_stats", "params": {}},
    )
    assert init.status_code == 200
    body = init.json()
    assert body["ok"] is True

    live = get_session().get_agent(agent.id)
    assert live is not None
    assert "skills_plugin" in live.private_data
    assert '"STR": 10' in live.private_data
    assert '"CON": 10' in live.private_data

    again = client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "init_stats", "params": {}},
    )
    assert again.status_code == 400
    assert "already" in str(again.json().get("detail", "")).lower()

    panel = client.get("/api/plugins/rpg/panel").json()
    assert "init_stats" not in str(panel["panel"])


def test_pass_handler_inventory_pick_up(client, monkeypatch):
    _enable_skills(client)
    assert client.post("/api/plugins/rpg/enable").json()["ok"] is True

    agent = create_agent(
        name="Scout",
        position=(0, 0),
        personality=".",
        is_player=True,
    )
    relic = create_object(
        name="Relic",
        position=(0, 1),
        passive_description="A glowing relic.",
        blocks_movement=False,
    )
    add_object_action(
        relic.id,
        ObjectAction(
            name="snatch",
            range=1,
            handler_id="skill_check",
            handler_params={
                "stat": "DEX",
                "dc": "10",
                "pass_handler": "inventory_pick_up",
                "fail_handler": "delete_self",
                "fail_result": "The plate snaps shut.",
                "fail_passive": "{actor} triggers the plate.",
            },
            result="You snatch the relic.",
            passive_result="{actor} snatches the relic.",
        ),
    )
    import studio_plugin_rpg.skills.dice as skills_dice

    monkeypatch.setattr(skills_dice, "roll_d20", lambda rng=None: 15)
    client.post("/api/active-agent", json={"name_or_id": agent.id})
    response = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Grab it.",
                "action": "interact",
                "target": relic.id,
                "verb": "snatch",
            },
        },
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert "snatch the relic" in response.json()["message"].lower()

    session = get_session()
    assert session.find_object(relic.id) is None
    inv = session.get_extension("inventory")
    assert relic.id in {item["item_id"] for item in inv["by_agent"][agent.id]}


def test_fail_handler_delete_self(client, monkeypatch):
    _enable_skills(client)
    agent = create_agent(
        name="Scout",
        position=(0, 0),
        personality=".",
        is_player=True,
    )
    bait = create_object(
        name="Bait",
        position=(0, 1),
        passive_description="Suspicious bait.",
        blocks_movement=False,
    )
    add_object_action(
        bait.id,
        ObjectAction(
            name="grab",
            range=1,
            handler_id="skill_check",
            handler_params={
                "stat": "DEX",
                "dc": "20",
                "fail_handler": "delete_self",
                "fail_result": "The bait vanishes.",
                "fail_passive": "{actor} loses the bait.",
            },
            result="You grab it.",
            passive_result="{actor} grabs it.",
        ),
    )
    import studio_plugin_rpg.skills.dice as skills_dice

    monkeypatch.setattr(skills_dice, "roll_d20", lambda rng=None: 2)
    client.post("/api/active-agent", json={"name_or_id": agent.id})
    response = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Try.",
                "action": "interact",
                "target": bait.id,
                "verb": "grab",
            },
        },
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert "bait vanishes" in response.json()["message"].lower()
    assert get_session().find_object(bait.id) is None


def test_reject_skill_check_as_followup():
    from studio_plugin_rpg.skills.handlers import validate_skill_check_params

    err = validate_skill_check_params({"stat": "STR", "dc": "10", "pass_handler": "skill_check"})
    assert err is not None
    assert "cannot be skill_check" in err


def test_legacy_chm_stat_is_read_as_cha(client):
    """Saves from before 2.0 spell Charisma "CHM"; they keep their score as CHA."""
    import sys

    dice = sys.modules["studio_plugin_rpg.skills.dice"]
    stats = dice.normalize_stats({"CHM": 16, "STR": 12})
    assert stats["CHA"] == 16
    assert stats["STR"] == 12
    assert "CHM" not in stats
    assert dice.canonical_stat_name(" chm ") == "CHA"
    check = dice.resolve_check(stats=stats, skills={}, stat="CHM", skill=None, dc=10, roll=10)
    assert check["stat"] == "CHA"
    assert check["modifier"] == 3


def test_skill_check_accepts_legacy_chm_param(client):
    import sys

    handlers = sys.modules["studio_plugin_rpg.skills.handlers"]
    assert handlers.validate_skill_check_params({"stat": "CHM", "dc": "12"}) is None
    assert handlers.validate_skill_check_params({"stat": "CHA", "dc": "12"}) is None


def _merge_agent_form(client, values, private_data=""):
    response = client.post(
        "/api/entity-form-sections/merge",
        json={"kind": "agent", "private_data": private_data, "values": values},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True, body
    return body["private_data"]


def test_agent_form_lists_ability_and_hp_sections(client):
    _enable_skills(client)
    body = client.get("/api/entity-form-sections", params={"kind": "agent"}).json()
    titles = [section["title"] for section in body["sections"]]
    assert titles == ["Ability scores", "Hit points", "Gear", "Conditions"]
    names = [field["name"] for field in body["sections"][0]["fields"]]
    assert names[:6] == [
        f"efs_rpg_abilities_stat_{stat}" for stat in ("STR", "DEX", "CON", "INT", "WIS", "CHA")
    ]
    assert body["sections"][0]["fields"][0]["value"] == "10"


def test_agent_form_writes_stats_skills_and_hp(client):
    import json

    _enable_skills(client)
    text = _merge_agent_form(
        client,
        {
            "efs_rpg_abilities_stat_DEX": "14",
            "efs_rpg_abilities_stat_STR": "8",
            "efs_rpg_abilities_skills": "stealth 3, persuasion: 1, lock picking=2, sneaky",
            "efs_rpg_hit_points_max_hp": "7",
            "efs_rpg_hit_points_hp": "",
        },
    )
    data = json.loads(text)
    assert data["skills_plugin"]["stats"]["DEX"] == 14
    assert data["skills_plugin"]["stats"]["STR"] == 8
    assert data["skills_plugin"]["skills"] == {
        "stealth": 3,
        "persuasion": 1,
        "lock picking": 2,
        "sneaky": 1,
    }
    assert data["combat_plugin"] == {"hp": 7, "max_hp": 7}


def test_agent_form_leaves_private_data_empty_when_untouched(client):
    _enable_skills(client)
    text = _merge_agent_form(
        client,
        {
            "efs_rpg_abilities_stat_DEX": "10",
            "efs_rpg_abilities_skills": "",
            "efs_rpg_hit_points_max_hp": "",
            "efs_rpg_hit_points_hp": "",
        },
    )
    assert text == ""


def test_agent_form_prefills_existing_sheet_and_keeps_legacy_chm(client):
    import json

    _enable_skills(client)
    agent = create_agent(name="Bard", position=(0, 0), personality="Sings.", is_player=True)
    session = get_session()
    session.set_entity_private_data(
        agent.id,
        json.dumps(
            {
                "skills_plugin": {"stats": {"CHM": 16}, "skills": {"perform": 4}},
                "combat_plugin": {"hp": 3, "max_hp": 9},
            }
        ),
    )
    body = client.get(
        "/api/entity-form-sections", params={"kind": "agent", "entity_id": agent.id}
    ).json()
    values = {
        field["name"]: field["value"] for section in body["sections"] for field in section["fields"]
    }
    assert values["efs_rpg_abilities_stat_CHA"] == "16"
    assert values["efs_rpg_abilities_skills"] == "perform 4"
    assert values["efs_rpg_hit_points_max_hp"] == "9"
    assert values["efs_rpg_hit_points_hp"] == "3"
