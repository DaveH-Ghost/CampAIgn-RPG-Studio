"""Combat plugin integration tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from backend.app import create_app
from backend.initiative import get_initiative_state, put_initiative, remove_agent
from backend.plugin_registry import clear_plugin_registry_for_tests
from backend.plugin_upload import load_all_plugins
from backend.session_store import reset_session_store
from campaign_rpg_engine import (
    clear_event_listeners_for_tests,
    clear_turn_verbs_for_tests,
)
from campaign_rpg_engine.prompt_slots.registry import clear_prompt_slots_for_tests
from fastapi.testclient import TestClient
from reference_handlers import register_reference_handlers
from tests.world_helpers import (
    create_agent,
    edit_agent,
    get_session,
)

_PLUGINS_DIR = Path(__file__).resolve().parent.parent / "plugins"


@pytest.fixture(autouse=True)
def _fresh_combat_plugin_state():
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


def _enable_deps(client):
    assert client.post("/api/plugins/rpg/enable").json()["ok"] is True
    assert client.post("/api/plugins/rpg/enable").json()["ok"] is True
    assert client.post("/api/plugins/rpg/enable").json()["ok"] is True


def _weapon_private_data(**overrides):
    block = {
        "slot": "weapon",
        "action": "swing",
        "range": 1,
        "attack_stat": "STR",
        "accuracy_bonus": 5,
        "damage": "1d4+10",
        "req": {},
    }
    block.update(overrides)
    return json.dumps({"combat_plugin": block})


def _armor_private_data(**overrides):
    block = {
        "slot": "armor",
        "base_ac": 12,
        "ac_stat": "DEX",
        "ac_stat_cap": 2,
        "req": {},
    }
    block.update(overrides)
    return json.dumps({"combat_plugin": block})


def _give_item(session, agent_id: str, item: dict):
    inv = session.get_extension("inventory")
    if not isinstance(inv, dict):
        inv = {"by_agent": {}}
        session.set_extension("inventory", inv)
    by_agent = inv.setdefault("by_agent", {})
    items = list(by_agent.get(agent_id) or [])
    items.append(item)
    by_agent[agent_id] = items


def _setup_fighters(client):
    _enable_deps(client)
    fighter = create_agent(
        name="Fighter",
        position=(0, 0),
        personality="Brave.",
        is_player=True,
    )
    foe = create_agent(
        name="Foe",
        position=(1, 0),
        personality="Mean.",
        is_player=False,
    )
    session = get_session()
    put_initiative(session, enabled=True, order=[fighter.id, foe.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    return fighter, foe


def test_combat_plugin_in_catalog(client):
    response = client.get("/api/plugins")
    assert response.status_code == 200
    ids = {p["id"] for p in response.json()["plugins"]}
    assert "rpg" in ids


def test_start_combat_rolls_initiative_when_off(client):
    import json

    from backend.initiative import get_initiative_state

    _enable_deps(client)
    quick = create_agent(name="Quick", position=(0, 0), personality="x")
    slow = create_agent(name="Slow", position=(1, 0), personality="x")
    session = get_session()
    session.set_entity_private_data(quick.id, json.dumps({"skills_plugin": {"stats": {"DEX": 20}}}))
    session.set_entity_private_data(slow.id, json.dumps({"skills_plugin": {"stats": {"DEX": 1}}}))
    response = client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "start_combat", "params": {}},
    )
    assert response.status_code == 200, response.text
    init = get_initiative_state(session)
    assert init["enabled"] is True
    assert set(init["order"]) >= {quick.id, slow.id}
    assert "initiative rolls" in response.json()["message"].lower()


def test_start_combat_seeds_hp_and_end_clears(client):
    fighter, foe = _setup_fighters(client)
    response = client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "start_combat", "params": {}},
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    session = get_session()
    assert session.get_extension("combat")["active"] is True
    for agent in (session.get_agent(fighter.id), session.get_agent(foe.id)):
        data = json.loads(agent.private_data)
        assert data["combat_plugin"]["hp"] == 10
        assert data["combat_plugin"]["max_hp"] == 10

    end = client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "end_combat", "params": {}},
    )
    assert end.json()["ok"] is True
    assert get_session().get_extension("combat")["active"] is False
    # The fight's turn order ends with it: people who surrendered can act again,
    # and the next fight rolls fresh instead of reusing this order.
    from backend.initiative import initiative_enabled

    assert initiative_enabled(get_session()) is False


def test_emit_combat_start_tag(client):
    fighter, foe = _setup_fighters(client)
    del foe
    session = get_session()
    import studio_plugin_rpg.combat.state as combat_state

    combat_state.ensure_combat_state(session)
    assert session.get_extension("combat").get("active") is not True
    result = session.emit_area_event("[Combat Start] Fight!")
    assert result.ok
    assert session.get_extension("combat")["active"] is True
    data = json.loads(session.get_agent(fighter.id).private_data)
    assert data["combat_plugin"]["hp"] == 10


def test_equip_unequip_and_inventory_equipped_marker(client):
    fighter, _foe = _setup_fighters(client)
    session = get_session()
    sword = {
        "item_id": "obj_sword_1",
        "name": "Longsword",
        "private_data": _weapon_private_data(req={"STR": 20}),
        "actions": {},
    }
    _give_item(session, fighter.id, sword)

    # Fail equip on unmet req
    bad = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Try equip.",
                "action": "verb",
                "verb": "equip",
                "target": "obj_sword_1",
            },
        },
    )
    assert bad.status_code == 200
    assert "requirement" in bad.json()["message"].lower() or "STR" in bad.json()["message"]

    sword["private_data"] = _weapon_private_data(req={})
    session.get_extension("inventory")["by_agent"][fighter.id] = [sword]
    put_initiative(session, enabled=True, order=[fighter.id, _foe.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})

    ok = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Equip.",
                "action": "verb",
                "verb": "equip",
                "target": "obj_sword_1",
            },
        },
    )
    assert ok.json()["ok"] is True
    assert session.get_extension("combat")["by_agent"][fighter.id]["equipped_weapon"] == (
        "obj_sword_1"
    )

    import studio_plugin_rpg.inventory as inv_plugin

    text = inv_plugin._format_inventory_prompt(session, fighter.id)
    assert "[equipped]" in text

    put_initiative(session, enabled=True, order=[fighter.id, _foe.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    unequip = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Unequip.",
                "action": "verb",
                "verb": "unequip",
                "target": "weapon",
            },
        },
    )
    assert unequip.json()["ok"] is True
    assert session.get_extension("combat")["by_agent"][fighter.id]["equipped_weapon"] is None


def test_drop_equipped_weapon_clears_combat_slot(client):
    fighter, _foe = _setup_fighters(client)
    session = get_session()
    sword = {
        "item_id": "obj_sword_drop",
        "name": "Droppable",
        "private_data": _weapon_private_data(req={}),
        "actions": {},
        "blocks_movement": False,
    }
    _give_item(session, fighter.id, sword)
    put_initiative(session, enabled=True, order=[fighter.id, _foe.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    assert (
        client.post(
            "/api/turn/manual",
            json={
                "compound_turn": {
                    "reasoning": "Equip.",
                    "action": "verb",
                    "verb": "equip",
                    "target": "obj_sword_drop",
                },
            },
        ).json()["ok"]
        is True
    )
    assert session.get_extension("combat")["by_agent"][fighter.id]["equipped_weapon"] == (
        "obj_sword_drop"
    )
    put_initiative(session, enabled=True, order=[fighter.id, _foe.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    drop = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Drop equipped.",
                "action": "verb",
                "verb": "drop",
                "target": "obj_sword_drop",
            },
        },
    )
    assert drop.json()["ok"] is True, drop.json()
    assert session.get_extension("combat")["by_agent"][fighter.id]["equipped_weapon"] is None


def test_attack_refused_outside_combat_unarmed_in_combat(client, monkeypatch):
    fighter, foe = _setup_fighters(client)
    session = get_session()

    refused = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Punch.",
                "action": "verb",
                "verb": "unarmed",
                "target": foe.id,
            },
        },
    )
    assert refused.json()["ok"] is True
    assert "outside of combat" in refused.json()["message"].lower()

    put_initiative(session, enabled=True, order=[fighter.id, foe.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    assert client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "start_combat", "params": {}},
    ).json()["ok"]

    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice, "roll_d20", lambda rng=None: 15)
    monkeypatch.setattr(
        combat_dice,
        "roll_damage",
        lambda expr, rng=None: {
            "expr": expr,
            "rolls": [4],
            "modifier": 0,
            "total": 4,
            "detail": "1d4=4",
        },
    )

    hit = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Punch.",
                "action": "verb",
                "verb": "unarmed",
                "target": foe.id,
            },
        },
    )
    body = hit.json()
    assert body["ok"] is True
    assert "hit" in body["message"].lower() or "miss" in body["message"].lower()
    foe_agent = session.get_agent(foe.id)
    hp = json.loads(foe_agent.private_data)["combat_plugin"]["hp"]
    assert hp in (6, 10)  # hit → 6, miss → 10


def test_combat_prompt_lists_initiative_combatants(client):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    assert client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "start_combat", "params": {}},
    ).json()["ok"]

    import studio_plugin_rpg.combat.prompt as combat_prompt

    text = combat_prompt.format_combat_prompt(session, session.get_agent(fighter.id))
    assert "Combatants (initiative order" in text
    assert f"Fighter ({fighter.id})" in text
    assert f"Foe ({foe.id})" in text
    assert "you" in text
    assert "current turn" in text


def _add_lackey(session, foe):
    """A second foe on Foe's side who stays up, so downing Foe does not end the fight."""
    from studio_plugin_rpg.combat import teams

    lackey = create_agent(name="Lackey", position=(4, 4), personality=".")
    fight = teams.fight_teams(session)
    fight[lackey.id] = fight.get(foe.id) or "foes"
    teams.set_fight_teams(session, fight)
    return lackey


def test_downed_removes_from_initiative(client, monkeypatch):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    assert client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "start_combat", "params": {}},
    ).json()["ok"]
    _add_lackey(session, foe)

    # Set foe to 1 HP
    session.set_entity_private_data(
        foe.id,
        json.dumps({"combat_plugin": {"hp": 1, "max_hp": 10}}),
    )

    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice, "roll_d20", lambda rng=None: 20)
    monkeypatch.setattr(
        combat_dice,
        "roll_damage",
        lambda expr, rng=None: {
            "expr": expr,
            "rolls": [4],
            "modifier": 0,
            "total": 4,
            "detail": "1d4=4",
        },
    )

    hit = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Finish them.",
                "action": "verb",
                "verb": "unarmed",
                "target": foe.id,
            },
        },
    )
    assert hit.json()["ok"] is True
    order = get_initiative_state(session).get("order") or []
    assert foe.id not in order
    assert fighter.id in order
    assert json.loads(session.get_agent(foe.id).private_data)["combat_plugin"]["hp"] == 0

    # Already downed / off initiative — further attacks must fail (no damage / no re-down).
    put_initiative(session, enabled=True, order=[fighter.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    blocked = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Hit a corpse.",
                "action": "verb",
                "verb": "unarmed",
                "target": foe.id,
            },
        },
    )
    body = blocked.json()
    assert body["ok"] is True  # turn runs; verb returns an error string as result
    msg = (body.get("message") or "").lower()
    assert "downed" in msg or "not in the fight" in msg
    assert json.loads(session.get_agent(foe.id).private_data)["combat_plugin"]["hp"] == 0


def test_gm_panel_equip_active_agent(client):
    fighter, _foe = _setup_fighters(client)
    session = get_session()
    sword = {
        "item_id": "obj_gm_equip_sword",
        "name": "Spear",
        "private_data": _weapon_private_data(req={}),
        "actions": {},
    }
    _give_item(session, fighter.id, sword)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    equip_res = client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "equip_item", "params": {"item_id": "obj_gm_equip_sword"}},
    )
    assert equip_res.json()["ok"] is True, equip_res.json()
    assert session.get_extension("combat")["by_agent"][fighter.id]["equipped_weapon"] == (
        "obj_gm_equip_sword"
    )
    unequip_res = client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "unequip_item", "params": {"item_id": "obj_gm_equip_sword"}},
    )
    assert unequip_res.json()["ok"] is True
    assert session.get_extension("combat")["by_agent"][fighter.id]["equipped_weapon"] is None


def test_combat_prompt_says_not_in_combat_when_inactive(client):
    fighter, _foe = _setup_fighters(client)
    session = get_session()
    import studio_plugin_rpg.combat.prompt as combat_prompt

    text = combat_prompt.format_combat_prompt(session, session.get_agent(fighter.id))
    assert "You are currently not in combat" in text
    assert "The game master starts combat; attack verbs" in text


def test_remove_agent_repairs_index():
    session = get_session()
    a = create_agent(name="A", position=(0, 0), personality="x")
    b = create_agent(name="B", position=(1, 0), personality="x")
    c = create_agent(name="C", position=(2, 0), personality="x")
    put_initiative(session, enabled=True, order=[a.id, b.id, c.id], index=1)
    remove_agent(session, b.id)
    state = get_initiative_state(session)
    assert state["order"] == [a.id, c.id]
    assert state["index"] == 1
    assert state["order"][state["index"]] == c.id


def test_equip_armor_and_swing_attack(client, monkeypatch):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    _give_item(
        session,
        fighter.id,
        {
            "item_id": "obj_sword_1",
            "name": "Longsword",
            "private_data": _weapon_private_data(accuracy_bonus=20, damage="1d4"),
            "actions": {},
        },
    )
    _give_item(
        session,
        foe.id,
        {
            "item_id": "obj_armor_1",
            "name": "Leather",
            "private_data": _armor_private_data(base_ac=30),
            "actions": {},
        },
    )
    import studio_plugin_rpg.combat.state as combat_state

    combat_state.set_equipped_armor(session, foe.id, "obj_armor_1")

    put_initiative(session, enabled=True, order=[fighter.id, foe.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    assert (
        client.post(
            "/api/turn/manual",
            json={
                "compound_turn": {
                    "reasoning": "Sword.",
                    "action": "verb",
                    "verb": "equip",
                    "target": "obj_sword_1",
                },
            },
        ).json()["ok"]
        is True
    )
    put_initiative(session, enabled=True, order=[fighter.id, foe.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    assert client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "start_combat", "params": {}},
    ).json()["ok"]

    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice, "roll_d20", lambda rng=None: 1)

    miss = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Swing.",
                "action": "verb",
                "verb": "swing",
                "target": foe.id,
            },
        },
    )
    assert miss.json()["ok"] is True, miss.json()
    assert "miss" in miss.json()["message"].lower()


STARTER_TEMPLATES = sorted(
    p
    for p in (Path(__file__).resolve().parent.parent / "entity_templates").glob("rpg-*.json")
    if p.stem
    not in ("rpg-rope", "rpg-healing-potion", "rpg-fire-wand", "rpg-firebomb")  # not equipment
)


@pytest.mark.parametrize("path", STARTER_TEMPLATES, ids=lambda p: p.stem)
def test_starter_templates_are_valid_equipment(path):
    import studio_plugin_rpg.combat.sheet as combat_sheet

    template = json.loads(path.read_text(encoding="utf-8"))
    assert template["kind"] == "object"
    block = combat_sheet.parse_item_combat({"private_data": template["private_data"]})
    assert block is not None and block["slot"] in ("weapon", "armor")
    actions = template["actions_detail"]
    assert actions["pick_up"]["handler_id"] == "inventory_pick_up"
    if block["slot"] == "weapon":
        attacks = [d for d in actions.values() if d.get("handler_id") == "combat_attack"]
        assert len(attacks) == 1
        assert attacks[0]["range"] == block["range"]
        assert block["tags"], "starter weapons are tagged (simple/martial, crude, ...)"


def test_weapon_skill_bonus_matches_tags():
    import studio_plugin_rpg.combat.attack as combat_attack

    bonus = combat_attack.weapon_skill_bonus
    assert bonus({"crude weapons": 2}, ["simple", "crude"]) == ("crude weapons", 2)
    assert bonus({"Crude": 1}, ["crude"]) == ("Crude", 1)
    assert bonus({"crude weapon": 3}, ["crude"]) == ("crude weapon", 3)
    # Only the best matching skill counts; they do not stack.
    assert bonus({"crude weapons": 2, "simple weapons": 1}, ["simple", "crude"]) == (
        "crude weapons",
        2,
    )
    assert bonus({"stealth": 4}, ["crude"]) == ("", 0)
    assert bonus({"crude weapons": 2}, []) == ("", 0)


def test_weapon_tags_form_field_round_trip():
    import studio_plugin_rpg.combat.form_section as combat_form

    block = combat_form.apply_equipment_values(
        None, {"kind": "weapon", "damage": "1d6", "tags": "Crude,  simple, crude"}
    )
    assert block["tags"] == ["crude", "simple"]


def test_crude_weapons_skill_adds_to_attack_roll(client, monkeypatch):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    import studio_plugin_rpg.skills.sheet as skills_sheet

    skills_sheet.write_sheet(
        session,
        session.get_agent(fighter.id),
        stats={"STR": 10},
        skills={"crude weapons": 3},
    )
    granted = client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "grant_from_template", "params": {"template_id": "rpg-club"}},
    )
    assert granted.json()["ok"], granted.text
    items = session.extensions["inventory"]["by_agent"][fighter.id]
    club = next(item for item in items if item["name"] == "Club")
    assert client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "equip_item", "params": {"item_id": club["item_id"]}},
    ).json()["ok"]
    assert client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "start_combat", "params": {}},
    ).json()["ok"]

    import studio_plugin_rpg.combat.prompt as combat_prompt

    prompt = combat_prompt.format_combat_prompt(session, session.get_agent(fighter.id))
    assert "+3 to hit from your crude weapons skill" in prompt

    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice, "roll_d20", lambda rng=None: 7)
    put_initiative(session, enabled=True, order=[fighter.id, foe.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    hit = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Bash.",
                "action": "verb",
                "verb": "bash",
                "target": foe.id,
            },
        },
    )
    assert hit.json()["ok"] is True, hit.text
    # 7 + STR 0 + crude weapons 3 = 10 vs the foe's unarmored AC 10: a hit.
    assert "d20=7+STR+0+crude weapons+3=10 vs AC 10" in hit.json()["message"]
    assert "You hit" in hit.json()["message"]


def test_starter_dagger_grants_equips_and_attacks(client, monkeypatch):
    assert STARTER_TEMPLATES, "starter templates missing"
    fighter, foe = _setup_fighters(client)
    session = get_session()
    granted = client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "grant_from_template", "params": {"template_id": "rpg-dagger"}},
    )
    assert granted.json()["ok"], granted.text
    items = session.extensions["inventory"]["by_agent"][fighter.id]
    dagger = next(item for item in items if item["name"] == "Dagger")
    equipped = client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "equip_item", "params": {"item_id": dagger["item_id"]}},
    )
    assert equipped.json()["ok"], equipped.text
    assert client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "start_combat", "params": {}},
    ).json()["ok"]

    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice, "roll_d20", lambda rng=None: 20)
    hit = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Stab.",
                "action": "verb",
                "verb": "stab",
                "target": foe.id,
            },
        },
    )
    assert hit.json()["ok"] is True, hit.text
    hp = json.loads(session.get_agent(foe.id).private_data)["combat_plugin"]["hp"]
    assert hp < 10


def test_agent_template_keeps_gear_and_equipment(client, tmp_path, monkeypatch):
    """Save a goblin with a spear as a template; each copy gets its own equipped spear."""
    import backend.entity_templates_api as eta

    _enable_deps(client)
    goblin = create_agent(name="Goblin", position=(1, 1), personality=".")
    client.post("/api/active-agent", json={"name_or_id": goblin.id})
    granted = client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "grant_from_template", "params": {"template_id": "rpg-spear"}},
    )
    assert granted.json()["ok"], granted.text
    session = get_session()
    spear_id = session.extensions["inventory"]["by_agent"][goblin.id][0]["item_id"]
    assert client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "equip_item", "params": {"item_id": spear_id}},
    ).json()["ok"]

    monkeypatch.setattr(eta, "_template_path", lambda name: tmp_path / name)
    monkeypatch.setattr(eta, "_ensure_templates_dir", lambda: tmp_path)
    saved = eta.save_entity_from_world(
        session, kind="agent", entity_id=goblin.id, filename="goblin.json"
    )
    assert saved["ok"], saved
    data = json.loads((tmp_path / "goblin.json").read_text(encoding="utf-8"))
    assert data["plugin_data"]["rpg"]["equipped_weapon"] == 0

    cstate = sys.modules["studio_plugin_rpg.combat.state"]
    ids = {spear_id}
    for pos in ((3, 1), (3, 3)):
        spawned = eta.spawn_entity_template(session, "goblin", position=pos)
        assert spawned["ok"], spawned
        assert "Equipped: Spear" in spawned["message"]
        items = session.extensions["inventory"]["by_agent"][spawned["entity_id"]]
        assert len(items) == 1
        assert cstate.get_equipped_weapon_id(session, spawned["entity_id"]) == items[0]["item_id"]
        ids.add(items[0]["item_id"])
    assert len(ids) == 3, "every copy gets its own spear id"


def test_weapon_on_hit_stun_skips_targets_next_turn(client, monkeypatch):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    assert client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "grant_from_template", "params": {"template_id": "rpg-club"}},
    ).json()["ok"]
    items = session.extensions["inventory"]["by_agent"][fighter.id]
    club = next(item for item in items if item["name"] == "Club")
    club["actions"]["bash"]["handler_params"]["on_hit_stun"] = "1"
    assert client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "equip_item", "params": {"item_id": club["item_id"]}},
    ).json()["ok"]
    assert client.post(
        "/api/plugins/rpg/action", json={"action_id": "start_combat", "params": {}}
    ).json()["ok"]
    put_initiative(session, enabled=True, order=[fighter.id, foe.id], index=0)

    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice, "roll_d20", lambda rng=None: 20)
    hit = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Bash.",
                "action": "verb",
                "verb": "bash",
                "target": foe.id,
            }
        },
    ).json()
    assert hit["ok"] is True, hit
    assert "stunned for 1 turn" in hit["message"]
    from studio_plugin_rpg import conditions

    assert conditions.is_stunned(session.get_agent(foe.id))


def test_gear_section_gives_and_equips_chosen_items(client):
    _enable_deps(client)
    goblin = create_agent(name="Goblin", position=(1, 1), personality=".")
    form = client.get(
        "/api/entity-form-sections", params={"kind": "agent", "entity_id": goblin.id}
    ).json()
    gear = next(s for s in form["sections"] if s["title"] == "Gear")
    weapon_field = next(f for f in gear["fields"] if f["name"].endswith("_weapon"))
    labels = [o["label"] for o in weapon_field["options"]]
    assert "Spear" in labels and "Leather armor" not in labels and "Rope" not in labels

    body = client.post(
        "/api/entity-form-sections/after-save",
        json={
            "kind": "agent",
            "entity_id": goblin.id,
            "values": {
                "efs_rpg_gear_weapon": "rpg-spear",
                "efs_rpg_gear_armor": "rpg-leather-armor",
            },
        },
    ).json()
    assert body["ok"], body
    assert "Equipped Spear." in body["message"] and "Equipped Leather armor." in body["message"]
    session = get_session()
    cstate = sys.modules["studio_plugin_rpg.combat.state"]
    items = session.extensions["inventory"]["by_agent"][goblin.id]
    assert {i["name"] for i in items} == {"Spear", "Leather armor"}
    assert cstate.get_equipped_weapon_id(session, goblin.id) is not None

    # Saving again with the same picks changes nothing; the form shows them selected.
    again = client.post(
        "/api/entity-form-sections/after-save",
        json={
            "kind": "agent",
            "entity_id": goblin.id,
            "values": {
                "efs_rpg_gear_weapon": "rpg-spear",
                "efs_rpg_gear_armor": "rpg-leather-armor",
            },
        },
    ).json()
    assert again["message"] == ""
    assert len(session.extensions["inventory"]["by_agent"][goblin.id]) == 2
    form = client.get(
        "/api/entity-form-sections", params={"kind": "agent", "entity_id": goblin.id}
    ).json()
    gear = next(s for s in form["sections"] if s["title"] == "Gear")
    assert next(f for f in gear["fields"] if f["name"].endswith("_weapon"))["value"] == "rpg-spear"

    # "(none)" unequips but keeps the item.
    client.post(
        "/api/entity-form-sections/after-save",
        json={"kind": "agent", "entity_id": goblin.id, "values": {"efs_rpg_gear_weapon": ""}},
    )
    assert cstate.get_equipped_weapon_id(session, goblin.id) is None
    assert len(session.extensions["inventory"]["by_agent"][goblin.id]) == 2


def test_starter_rope_template_is_valid():
    from campaign_rpg_engine.entity_templates import validate_template

    path = Path(__file__).resolve().parent.parent / "entity_templates" / "rpg-rope.json"
    template = json.loads(path.read_text(encoding="utf-8"))
    assert validate_template(template) is None
    assert template["actions_detail"]["tie_up"]["handler_id"] == "apply_condition_to_target"


def test_loaded_copies_get_numbered_names(client, tmp_path, monkeypatch):
    import backend.entity_templates_api as eta

    goblin = create_agent(name="Goblin", position=(1, 1), personality=".")
    monkeypatch.setattr(eta, "_template_path", lambda name: tmp_path / name)
    monkeypatch.setattr(eta, "_ensure_templates_dir", lambda: tmp_path)
    session = get_session()
    assert eta.save_entity_from_world(
        session, kind="agent", entity_id=goblin.id, filename="goblin.json"
    )["ok"]
    names = []
    for pos in ((3, 1), (3, 3)):
        spawned = eta.spawn_entity_template(session, "goblin", position=pos)
        assert "memory=" not in spawned["message"] and "'list'" not in spawned["message"]
        names.append(session.get_agent(spawned["entity_id"]).name)
    assert names == ["Goblin 2", "Goblin 3"]


def test_deleted_agent_gear_does_not_pass_to_a_new_agent_with_the_same_id(client):
    """Ids are reused: a new Goblin 2 must not inherit the deleted one's spear."""
    fighter, foe = _setup_fighters(client)
    session = get_session()
    client.post("/api/active-agent", json={"name_or_id": foe.id})
    assert client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "grant_from_template", "params": {"template_id": "rpg-spear"}},
    ).json()["ok"]
    spear = session.extensions["inventory"]["by_agent"][foe.id][0]
    assert client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "equip_item", "params": {"item_id": spear["item_id"]}},
    ).json()["ok"]

    assert session.delete_agent(foe.id).ok
    assert foe.id not in session.extensions["inventory"]["by_agent"]
    assert foe.id not in session.extensions["combat"]["by_agent"]

    # Simulate gear left behind while the plugin was off: a new agent starts empty.
    session.extensions["inventory"]["by_agent"]["agent_new_01"] = [dict(spear)]
    reborn = session.create_agent(name="New", position=(3, 3), personality=".")
    assert reborn.ok, reborn.message
    assert reborn.agent.id == "agent_new_01"
    assert "agent_new_01" not in session.extensions["inventory"]["by_agent"]


def _no_llm(monkeypatch):
    import backend.turn_runner as runner

    def boom(prompt):
        raise AssertionError("LLM must not be called for a downed or dead agent")

    monkeypatch.setattr(runner, "get_compound_turn", boom)


def test_downed_and_dead_agents_skip_their_turn(client, monkeypatch):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    _no_llm(monkeypatch)
    put_initiative(session, enabled=False, order=[], index=0)
    session.set_entity_private_data(foe.id, json.dumps({"combat_plugin": {"hp": 0, "max_hp": 10}}))
    body = client.post("/api/turn", json={"agent_id": foe.id}).json()
    assert body["ok"] is True, body
    assert body["message"] == "Foe is downed and cannot act."

    session.set_entity_private_data(
        foe.id, json.dumps({"combat_plugin": {"hp": 0, "max_hp": 10, "dead": True}})
    )
    body = client.post("/api/turn", json={"agent_id": foe.id}).json()
    assert body["message"] == "Foe is dead."

    # A player who is downed cannot act from the Manual turn / join client either.
    session.set_entity_private_data(
        fighter.id, json.dumps({"combat_plugin": {"hp": 0, "max_hp": 10}})
    )
    body = client.post(
        "/api/turn/manual",
        json={"compound_turn": {"reasoning": "Get up.", "move": "3,3"}},
    ).json()
    assert body["message"] == "Fighter is downed and cannot act."
    assert session.get_agent(fighter.id).position == (0, 0)


def test_frail_dies_at_zero_hp_and_status_reaches_both_maps(client, monkeypatch):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    assert client.post(
        "/api/plugins/rpg/action", json={"action_id": "start_combat", "params": {}}
    ).json()["ok"]
    _add_lackey(session, foe)
    session.set_entity_private_data(
        foe.id, json.dumps({"combat_plugin": {"hp": 1, "max_hp": 4, "traits": ["frail"]}})
    )
    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice, "roll_d20", lambda rng=None: 20)
    hit = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Smash.",
                "action": "verb",
                "verb": "unarmed",
                "target": foe.id,
            }
        },
    ).json()
    assert hit["ok"] is True, hit
    assert "Foe dies!" in hit["message"]
    block = json.loads(session.get_agent(foe.id).private_data)["combat_plugin"]
    assert block["dead"] is True and block["hp"] == 0
    texts = [e.text for e in session.areas[session.active_area_id].recent_events]
    assert any(t.startswith("[Death] Foe is killed by Fighter") for t in texts), texts
    _assert_fact(session, "[Death] Foe is killed by Fighter", {foe.id, fighter.id})

    state = client.get("/api/state").json()
    row = next(a for a in state["agents"] if a["id"] == foe.id)
    assert {"dead", "frail"} <= set(row["status"])  # traits show during combat
    seat = client.post("/api/seats", json={"agent_id": fighter.id}).json()
    view = client.get(
        "/api/player/view", headers={"Authorization": f"Bearer {seat['token']}"}
    ).json()
    row = next(a for a in view["agents"] if a["id"] == foe.id)
    assert {"dead", "frail"} <= set(row["status"])  # traits show during combat
    assert "private_data" not in row


def test_traits_and_dead_form_fields_round_trip():
    from studio_plugin_rpg.combat import form_section

    block = form_section.apply_hit_points_values(
        {"hp": 3, "max_hp": 7}, {"max_hp": "7", "hp": "0", "traits": "Frail, ", "dead": True}
    )
    assert block == {"hp": 0, "max_hp": 7, "traits": ["frail"], "dead": True}
    block = form_section.apply_hit_points_values(
        block, {"max_hp": "7", "hp": "7", "traits": "", "dead": False}
    )
    assert block == {"hp": 7, "max_hp": 7}


def test_traits_show_in_combat_and_ai_sees_who_is_down(client):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    session.set_entity_private_data(
        foe.id, json.dumps({"combat_plugin": {"hp": 4, "max_hp": 4, "traits": ["frail"]}})
    )
    ally = create_agent(name="Ally", position=(0, 1), personality=".")
    session.set_entity_private_data(ally.id, json.dumps({"combat_plugin": {"hp": 0, "max_hp": 8}}))

    # Out of combat: traits stay hidden on the map; downed still shows.
    rows = {a["id"]: a.get("status") for a in client.get("/api/state").json()["agents"]}
    assert rows[foe.id] is None and rows[ally.id] == ["downed"]

    assert client.post(
        "/api/plugins/rpg/action", json={"action_id": "start_combat", "params": {}}
    ).json()["ok"]
    rows = {a["id"]: a.get("status") for a in client.get("/api/state").json()["agents"]}
    assert "frail" in rows[foe.id]

    from studio_plugin_rpg.combat import prompt

    mine = prompt.format_combat_prompt(session, session.get_agent(foe.id))
    assert "- Your traits: frail (dies at 0 HP instead of being downed)" in mine
    theirs = prompt.format_combat_prompt(session, session.get_agent(fighter.id))
    assert f"- Foe ({foe.id}) HP 4/4 [enemy, foes leader, frail]" in theirs
    assert f"- Ally ({ally.id}) is downed (0 HP, cannot act)." in theirs


def test_downed_and_dead_stay_out_of_a_new_turn_order(client):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    put_initiative(session, enabled=False, order=[], index=0)
    knocked = create_agent(name="Knocked", position=(2, 2), personality=".")
    corpse = create_agent(name="Corpse", position=(3, 3), personality=".")
    session.set_entity_private_data(
        knocked.id, json.dumps({"combat_plugin": {"hp": 0, "max_hp": 5}})
    )
    session.set_entity_private_data(
        corpse.id, json.dumps({"combat_plugin": {"hp": 0, "max_hp": 5, "dead": True}})
    )
    assert client.post(
        "/api/plugins/rpg/action", json={"action_id": "start_combat", "params": {}}
    ).json()["ok"]
    order = get_initiative_state(session)["order"]
    assert {fighter.id, foe.id} <= set(order)
    assert knocked.id not in order and corpse.id not in order

    # A GM-made order that still lists a downed character is cleaned up too.
    client.post("/api/plugins/rpg/action", json={"action_id": "end_combat", "params": {}})
    put_initiative(session, enabled=True, order=[fighter.id, knocked.id, foe.id], index=0)
    assert client.post(
        "/api/plugins/rpg/action", json={"action_id": "start_combat", "params": {}}
    ).json()["ok"]
    assert get_initiative_state(session)["order"] == [fighter.id, foe.id]


def _ruthless_setup(client, monkeypatch):
    """Fighter (player, Ruthless) next to Foe, who is downed; combat on; foe's turns skip."""
    fighter, foe = _setup_fighters(client)
    session = get_session()
    _no_llm(monkeypatch)
    assert client.post(
        "/api/plugins/rpg/action", json={"action_id": "start_combat", "params": {}}
    ).json()["ok"]
    _add_lackey(session, foe)
    put_initiative(session, enabled=True, order=[fighter.id, foe.id], index=0)
    session.set_entity_private_data(
        fighter.id, json.dumps({"combat_plugin": {"hp": 10, "max_hp": 10, "traits": ["ruthless"]}})
    )
    session.set_entity_private_data(foe.id, json.dumps({"combat_plugin": {"hp": 0, "max_hp": 10}}))
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    return fighter, foe, session


def _fighter_turn(client, **turn):
    payload = {"reasoning": "Go.", **turn}
    return client.post("/api/turn/manual", json={"compound_turn": payload}).json()


def _foe_turn(client, foe):
    return client.post("/api/turn", json={"agent_id": foe.id}).json()


def _events(session):
    return [e.text for e in session.areas[session.active_area_id].recent_events]


def _assert_fact(session, start: str, about: set[str] | None) -> None:
    """The area event starting with *start* is an engine fact about *about* (None: not a fact).

    On an engine without the fact mark (before Affinity 3 groundwork) only the text is checked.
    """
    events = session.areas[session.active_area_id].recent_events
    record = next((e for e in reversed(events) if e.text.startswith(start)), None)
    assert record is not None, [e.text for e in events]
    if not hasattr(record, "fact"):
        return
    if about is None:
        assert record.fact is False, record
    else:
        assert record.fact is True, record
        assert about <= set(record.about), record


def test_ruthless_execution_kills_at_start_of_next_turn(client, monkeypatch):
    fighter, foe, session = _ruthless_setup(client, monkeypatch)

    # The join client offers it, and the target shows it on the map.
    seat = client.post("/api/seats", json={"agent_id": fighter.id}).json()
    view = client.get(
        "/api/player/view", headers={"Authorization": f"Bearer {seat['token']}"}
    ).json()
    assert any(r["label"] == "Execute Foe" and "execute" in r["verbs"] for r in view["assist"])

    body = _fighter_turn(client, action="verb", verb="execute", target=foe.id)
    assert body["ok"] is True, body
    assert "dies at the start of your next turn" in body["message"]
    assert any(
        t.startswith("[Execution] Fighter prepares to execute Foe") for t in _events(session)
    )
    rows = {a["id"]: a.get("status") for a in client.get("/api/state").json()["agents"]}
    assert "being executed" in rows[foe.id]

    from studio_plugin_rpg.combat import prompt

    mine = prompt.format_combat_prompt(session, session.get_agent(fighter.id))
    assert "You are about to execute them" in mine
    assert not json.loads(session.get_agent(foe.id).private_data)["combat_plugin"].get("dead")

    assert _foe_turn(client, foe)["message"] == "Foe is downed and cannot act."
    _fighter_turn(client, say="It is done.")
    assert json.loads(session.get_agent(foe.id).private_data)["combat_plugin"]["dead"] is True
    assert "[Death] Foe is executed by Fighter." in _events(session)
    _assert_fact(session, "[Death] Foe is executed by Fighter.", {foe.id, fighter.id})

    # Undo of that turn brings the foe back to downed with the execution pending.
    assert client.post("/api/turn/undo").json()["ok"] is True
    session = get_session()  # undo restores into a fresh session object
    assert not json.loads(session.get_agent(foe.id).private_data)["combat_plugin"].get("dead")
    from studio_plugin_rpg.combat import execution

    assert execution.pending_executions(session) == {fighter.id: foe.id}


@pytest.mark.parametrize("stopper", ["healed", "stunned", "moved"])
def test_ruthless_execution_can_be_stopped(client, monkeypatch, stopper):
    fighter, foe, session = _ruthless_setup(client, monkeypatch)
    assert _fighter_turn(client, action="verb", verb="execute", target=foe.id)["ok"]
    _foe_turn(client, foe)
    if stopper == "healed":
        session.set_entity_private_data(
            foe.id, json.dumps({"combat_plugin": {"hp": 3, "max_hp": 10}})
        )
        expected = "Foe is back on their feet"
    elif stopper == "stunned":
        from studio_plugin_rpg import conditions

        conditions.apply_condition(session, session.get_agent(fighter.id), "stunned", 1)
        expected = "Fighter is stunned"
    else:
        assert edit_agent(fighter.id, position=(4, 4)).ok
        expected = "no longer within 5 ft"
    _fighter_turn(client, say="Now.")
    assert not json.loads(session.get_agent(foe.id).private_data)["combat_plugin"].get("dead")
    assert any("execution of Foe fails" in t and expected in t for t in _events(session)), _events(
        session
    )


def test_only_ruthless_can_execute_and_end_combat_clears(client, monkeypatch):
    fighter, foe, session = _ruthless_setup(client, monkeypatch)
    session.set_entity_private_data(
        fighter.id, json.dumps({"combat_plugin": {"hp": 10, "max_hp": 10}})
    )
    body = _fighter_turn(client, action="verb", verb="execute", target=foe.id)
    assert "Only a Ruthless character" in body["message"]

    session.set_entity_private_data(
        fighter.id, json.dumps({"combat_plugin": {"hp": 10, "max_hp": 10, "traits": ["ruthless"]}})
    )
    _foe_turn(client, foe)
    assert _fighter_turn(client, action="verb", verb="execute", target=foe.id)["ok"]
    from studio_plugin_rpg.combat import execution

    assert execution.pending_executions(session) == {fighter.id: foe.id}
    client.post("/api/plugins/rpg/action", json={"action_id": "end_combat", "params": {}})
    assert execution.pending_executions(session) == {}


def test_undo_takes_back_plugin_data_changed_during_a_turn(client):
    """Undo used to keep in-place plugin changes (equipping, inventory) made by the turn."""
    fighter, foe = _setup_fighters(client)
    session = get_session()
    put_initiative(session, enabled=False, order=[], index=0)
    assert client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "grant_from_template", "params": {"template_id": "rpg-club"}},
    ).json()["ok"]
    club = next(
        i for i in session.extensions["inventory"]["by_agent"][fighter.id] if i["name"] == "Club"
    )
    body = _fighter_turn(client, action="verb", verb="equip", target=club["item_id"])
    assert body["ok"] is True, body
    from studio_plugin_rpg.combat import state as combat_state

    assert combat_state.get_equipped_weapon_id(session, fighter.id) == club["item_id"]
    assert client.post("/api/turn/undo").json()["ok"] is True
    assert combat_state.get_equipped_weapon_id(get_session(), fighter.id) is None


def test_end_combat_twice_announces_once(client):
    _setup_fighters(client)
    session = get_session()
    assert client.post(
        "/api/plugins/rpg/action", json={"action_id": "start_combat", "params": {}}
    ).json()["ok"]
    for _ in range(2):
        client.post("/api/plugins/rpg/action", json={"action_id": "end_combat", "params": {}})
    assert sum(t.startswith("[Combat End]") for t in _events(session)) == 1


def _start_with_teams(client, teams: dict[str, str]):
    params = {f"team:{aid}": team for aid, team in teams.items()}
    return client.post(
        "/api/plugins/rpg/action", json={"action_id": "start_combat", "params": params}
    ).json()


def test_teams_ranks_and_leaders(client, monkeypatch):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    put_initiative(session, enabled=False, order=[], index=0)
    boss = create_agent(name="Boss", position=(2, 0), personality=".")
    captive = create_agent(name="Captive", position=(3, 3), personality=".")
    session.set_entity_private_data(boss.id, json.dumps({"combat_plugin": {"rank": 3}}))

    body = _start_with_teams(
        client,
        {
            fighter.id: "Party",
            foe.id: "goblins",
            boss.id: "goblins",
            captive.id: "",
            "agent_01": "",
        },
    )
    assert body["ok"] is True, body
    order = get_initiative_state(session)["order"]
    # Blank team = bystander: in the turn order to talk, on no side.
    assert set(order) == {fighter.id, foe.id, boss.id, captive.id, "agent_01"}
    msg = body["message"]
    assert "Not fighting (can only talk):" in msg and "Captive" in msg
    assert "party: Fighter (leader)" in msg  # team order follows the rolled turn order
    assert "goblins: Boss (leader), Foe" in msg or "goblins: Foe, Boss (leader)" in msg
    from studio_plugin_rpg.combat import prompt, teams

    assert teams.leader(session, "goblins") == boss.id
    assert teams.saved_team(session.get_agent(fighter.id)) == "party"  # remembered for next time
    text = prompt.format_combat_prompt(session, session.get_agent(foe.id))
    assert "Your team: goblins (led by Boss)." in text
    assert f"- Fighter ({fighter.id}) HP 10/10 [enemy, party leader" in text
    assert "[ally, goblins leader" in text

    # Boss drops: Foe takes command, and everyone is told.
    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice, "roll_d20", lambda rng=None: 20)
    session.set_entity_private_data(
        boss.id, json.dumps({"combat_plugin": {"rank": 3, "hp": 1, "max_hp": 5, "team": "goblins"}})
    )
    put_initiative(session, enabled=True, order=[fighter.id, foe.id, boss.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    hit = _fighter_turn(client, action="verb", verb="unarmed", target=boss.id)
    assert "Boss is downed" in hit["message"], hit
    assert "[Command] Foe takes command of the goblins." in _events(session)
    assert teams.leader(session, "goblins") == foe.id

    # Teams end with the fight.
    client.post("/api/plugins/rpg/action", json={"action_id": "end_combat", "params": {}})
    assert teams.fight_teams(session) == {}


def test_allies_are_not_offered_as_attack_or_execute_targets(client, monkeypatch):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    _no_llm(monkeypatch)
    put_initiative(session, enabled=False, order=[], index=0)
    buddy = create_agent(name="Buddy", position=(0, 1), personality=".")
    assert _start_with_teams(client, {fighter.id: "party", buddy.id: "party", foe.id: "foes"})["ok"]
    seat = client.post("/api/seats", json={"agent_id": fighter.id}).json()
    view = client.get(
        "/api/player/view", headers={"Authorization": f"Bearer {seat['token']}"}
    ).json()
    labels = [r["label"] for r in view["assist"]]
    assert "Attack Foe" in labels and "Attack Buddy" not in labels

    session.set_entity_private_data(
        fighter.id, json.dumps({"combat_plugin": {"hp": 10, "max_hp": 10, "traits": ["ruthless"]}})
    )
    session.set_entity_private_data(
        buddy.id, json.dumps({"combat_plugin": {"hp": 0, "max_hp": 10}})
    )
    put_initiative(session, enabled=True, order=[fighter.id, foe.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    body = _fighter_turn(client, action="verb", verb="execute", target=buddy.id)
    assert "Buddy is not your enemy." in body["message"]


def _surrender_turn(client, agent, reasoning="We give up."):
    """Play *agent*'s turn by hand (GM-driven), as the surrender verb."""
    was = agent.is_player
    agent.is_player = True
    try:
        return client.post(
            "/api/turn/manual",
            json={"compound_turn": {"reasoning": reasoning, "action": "verb", "verb": "surrender"}},
        ).json()
    finally:
        agent.is_player = was


def _surrender_setup(client, monkeypatch):
    """Party (Fighter, a player seat) vs goblins (Foe leads, Goblin 2)."""
    fighter, foe = _setup_fighters(client)
    session = get_session()
    _no_llm(monkeypatch)
    put_initiative(session, enabled=False, order=[], index=0)
    gob2 = create_agent(name="Goblin 2", position=(1, 2), personality=".")
    session.set_entity_private_data(foe.id, json.dumps({"combat_plugin": {"rank": 2}}))
    body = _start_with_teams(client, {fighter.id: "party", foe.id: "goblins", gob2.id: "goblins"})
    assert body["ok"], body
    put_initiative(session, enabled=True, order=[foe.id, fighter.id, gob2.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": foe.id})
    return session, fighter, foe, gob2


def test_surrender_player_leader_accepts_and_team_leaves_fight(client, monkeypatch):
    session, fighter, foe, gob2 = _surrender_setup(client, monkeypatch)
    from studio_plugin_rpg.combat import prompt, surrender

    assert "Surrender (you lead your team)" in prompt.format_combat_prompt(session, foe)
    assert "Surrender (you lead" not in prompt.format_combat_prompt(session, gob2)

    res = _surrender_turn(client, session.get_agent(foe.id), "We give up.")
    assert res["ok"], res
    assert any("[Surrender] Foe surrenders for the goblins" in e for e in _events(session))
    assert surrender.pending(session) == [("goblins", "party")]

    # The player leader sees a question card and answers it from the join client.
    seat = client.post("/api/seats", json={"agent_id": fighter.id}).json()
    auth = {"Authorization": f"Bearer {seat['token']}"}
    view = client.get("/api/player/view", headers=auth).json()
    (question,) = view["questions"]
    assert "Foe surrenders for the goblins" in question["text"]
    assert question["gm_text"].endswith(
        "Accept for the party and let them leave the fight, or fight on?"
    )
    ans = client.post(
        "/api/player/answer",
        headers=auth,
        json={
            "plugin_id": question["plugin_id"],
            "question_id": question["id"],
            "option": "accept",
        },
    ).json()
    assert ans["ok"], ans
    assert ans["view"]["questions"] == []

    assert any("accepts the surrender of the goblins" in e for e in _events(session))
    order = get_initiative_state(session)["order"]
    assert order == [fighter.id]  # the goblins left the turn order
    assert any("The goblins lay down their arms" in e for e in _events(session))
    _assert_fact(session, "[Surrender] Foe surrenders for the goblins", {foe.id})
    _assert_fact(session, "[Surrender] Fighter accepts the surrender", {foe.id, fighter.id})
    _assert_fact(session, "[Surrender] The goblins lay down their arms", {foe.id})
    _assert_fact(session, "[Combat End]", None)
    assert any("Nobody is left to fight" in e for e in _events(session))
    # Nobody hostile is left, so the fight ends by itself: no more attacks, and
    # the turn order is off so the goblins can act (hand over a key) again.
    from backend.initiative import initiative_enabled
    from studio_plugin_rpg.combat import attack as combat_attack

    assert any(e.startswith("[Combat End]") for e in _events(session))
    assert initiative_enabled(session) is False
    assert combat_attack.can_attack(session, fighter.id) == "You cannot attack outside of combat."


def test_surrender_ai_leader_answers_out_of_turn(client, monkeypatch):
    session, fighter, foe, gob2 = _surrender_setup(client, monkeypatch)
    from studio_plugin_rpg.combat import surrender, teams

    # The party is led by an AI this time; the goblins' surrender goes to it right away.
    edit_agent(fighter.id, is_player=False)
    seen = {}

    def fake_ask(session_, leader_agent, team):
        seen["who"], seen["team"] = leader_agent.name, team
        return surrender.SurrenderReply(
            reasoning="They burned my village.", say="No mercy for raiders!", accept=False
        )

    monkeypatch.setattr(surrender, "ask_ai", fake_ask)
    res = _surrender_turn(client, session.get_agent(foe.id), "We give up.")
    assert res["ok"], res
    assert seen == {"who": "Fighter", "team": "goblins"}
    assert surrender.pending(session) == []
    assert not teams.at_peace(session, "goblins", "party")
    assert any(
        "Fighter refuses the surrender of the goblins" in e and "No mercy for raiders!" in e
        for e in _events(session)
    )
    assert not any("burned my village" in e for e in _events(session))  # reasoning stays private


def _gm_answers(client, option):
    (question,) = client.get("/api/questions").json()["questions"]
    return client.post(
        "/api/questions/answer",
        json={
            "agent_id": question["agent_id"],
            "plugin_id": question["plugin_id"],
            "question_id": question["id"],
            "option": option,
        },
    ).json()


def test_surrender_only_leader_and_gm_can_answer_on_main_screen(client, monkeypatch):
    session, fighter, foe, gob2 = _surrender_setup(client, monkeypatch)
    from studio_plugin_rpg.combat import surrender

    put_initiative(session, enabled=True, order=[gob2.id, foe.id, fighter.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": gob2.id})
    res = _surrender_turn(client, session.get_agent(gob2.id), "Run!")
    assert "Only your team's leader (Foe) can surrender" in json.dumps(res)

    put_initiative(session, enabled=True, order=[foe.id, fighter.id, gob2.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": foe.id})
    _surrender_turn(client, session.get_agent(foe.id), "Mercy.")
    body = _gm_answers(client, "accept")
    assert body["ok"], body
    assert any("accepts the surrender of the goblins" in e for e in _events(session))
    assert surrender.pending(session) == []


def test_surrender_an_ai_leader_could_not_answer_goes_to_the_gm(client, monkeypatch):
    session, fighter, foe, gob2 = _surrender_setup(client, monkeypatch)
    from studio_plugin_rpg.combat import surrender

    edit_agent(fighter.id, is_player=False)

    def boom(*_a):
        raise RuntimeError("no key")

    monkeypatch.setattr(surrender, "ask_ai", boom)
    _surrender_turn(client, session.get_agent(foe.id), "Mercy.")
    assert surrender.pending(session) == [("goblins", "party")]
    body = _gm_answers(client, "refuse")
    assert body["ok"], body
    assert surrender.pending(session) == []
    assert any("refuses the surrender of the goblins" in e for e in _events(session))


def _lethal_setup(client, monkeypatch, *, foe_hp=0):
    """Fighter (party, Lethal) vs Foe and Goblin 2 (goblins)."""
    fighter, foe = _setup_fighters(client)
    session = get_session()
    _no_llm(monkeypatch)
    put_initiative(session, enabled=False, order=[], index=0)
    gob2 = create_agent(name="Goblin 2", position=(1, 2), personality=".")
    body = _start_with_teams(client, {fighter.id: "party", foe.id: "goblins", gob2.id: "goblins"})
    assert body["ok"], body
    session.set_entity_private_data(
        fighter.id,
        json.dumps({"combat_plugin": {"hp": 10, "max_hp": 10, "traits": ["lethal"]}}),
    )
    session.set_entity_private_data(
        foe.id, json.dumps({"combat_plugin": {"hp": foe_hp, "max_hp": 10}})
    )
    session.set_entity_private_data(gob2.id, json.dumps({"combat_plugin": {"hp": 0, "max_hp": 10}}))
    return session, fighter, foe, gob2


def _panel_buttons(client):
    panel = client.get("/api/plugins/rpg/panel").json()
    out = []

    def walk(sections):
        for s in sections or []:
            if s.get("type") == "button":
                out.append((s["id"], s.get("label"), s.get("params")))
            walk(s.get("sections"))

    walk((panel.get("panel") or {}).get("sections"))
    return out


def test_lethal_no_kills_while_an_enemy_stands(client, monkeypatch):
    session, fighter, foe, gob2 = _lethal_setup(client, monkeypatch, foe_hp=3)
    from studio_plugin_rpg.combat import lethal

    assert lethal.finishing_blows(session) == []  # Foe is still standing
    assert ("end_combat", "End combat", None) in _panel_buttons(client)


def test_lethal_spares_a_team_whose_surrender_was_accepted(client, monkeypatch):
    session, fighter, foe, gob2 = _lethal_setup(client, monkeypatch)
    from studio_plugin_rpg.combat import lethal, teams

    teams.add_truce(session, "goblins", "party")
    assert lethal.finishing_blows(session) == []


def test_lethal_killer_must_be_standing(client, monkeypatch):
    session, fighter, foe, gob2 = _lethal_setup(client, monkeypatch)
    from studio_plugin_rpg.combat import lethal

    session.set_entity_private_data(
        fighter.id, json.dumps({"combat_plugin": {"hp": 0, "max_hp": 10, "traits": ["lethal"]}})
    )
    assert lethal.finishing_blows(session) == []


def _grant(client, session, agent, template_id):
    client.post("/api/active-agent", json={"name_or_id": agent.id})
    body = client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "grant_from_template", "params": {"template_id": template_id}},
    ).json()
    assert body["ok"], body
    return session.extensions["inventory"]["by_agent"][agent.id][-1]


def _set_hp(session, agent, hp, max_hp=10, **extra):
    session.set_entity_private_data(
        agent.id, json.dumps({"combat_plugin": {"hp": hp, "max_hp": max_hp, **extra}})
    )


def test_healing_potion_heals_yourself_and_is_used_up(client, monkeypatch):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    put_initiative(session, enabled=False, order=[], index=0)
    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice.random, "randint", lambda a, b: b)  # 2d4+2 -> 10
    potion = _grant(client, session, fighter, "rpg-healing-potion")
    _set_hp(session, fighter, 3)
    from studio_plugin_rpg.combat import prompt, sheet

    assert '"verb": "drink"' in prompt.format_combat_prompt(session, session.get_agent(fighter.id))
    seat = client.post("/api/seats", json={"agent_id": fighter.id}).json()
    view = client.get(
        "/api/player/view", headers={"Authorization": f"Bearer {seat['token']}"}
    ).json()
    assert ("Heal yourself with Healing potion", ["drink"]) in [
        (r["label"], r["verbs"]) for r in view["assist"]
    ]

    body = _fighter_turn(client, action="verb", verb="drink", target=potion["item_id"])
    assert body["ok"], body
    assert "now 10/10" in body["message"]
    assert sheet.get_hp_block(session.get_agent(fighter.id))["hp"] == 10
    assert session.extensions["inventory"]["by_agent"][fighter.id] == []  # used up


def test_healing_spell_costs_mana_and_gets_a_downed_ally_up(client, monkeypatch):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    put_initiative(session, enabled=False, order=[], index=0)
    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice.random, "randint", lambda a, b: 1)
    book = _grant(client, session, fighter, "rpg-healing-potion")
    # Turn the potion into a prayer book: "cure_wounds", others only, 3 mana, kept.
    items = session.extensions["inventory"]["by_agent"][fighter.id]
    action = dict(items[0]["actions"].pop("drink"))
    action["handler_params"] = {
        "heal": "1d8",
        "who": "others",
        "cost_resource": "mana",
        "cost_amount": "3",
        "use_up": "no",
    }
    items[0]["actions"]["cure_wounds"] = action
    items[0]["name"] = "Prayer book"
    from studio_plugin_rpg.inventory import state as inv_state

    inv_state.set_agent_items(session, fighter.id, items)
    _set_hp(session, fighter, 10)
    blob = json.loads(session.get_agent(fighter.id).private_data)
    blob["resources_plugin"] = {"mana": {"current": 5, "max": 10}}
    session.set_entity_private_data(fighter.id, json.dumps(blob))
    _set_hp(session, foe, 0)

    # A pending execution on the downed foe is called off by the heal.
    from studio_plugin_rpg.combat import execution, sheet

    execution._pending(session)["agent_x"] = {"target": foe.id}
    body = _fighter_turn(client, action="verb", verb="cure_wounds", target=fighter.id)
    assert "cannot heal yourself" in body["message"]
    body = _fighter_turn(client, action="verb", verb="cure_wounds", target=foe.id)
    assert body["ok"], body
    assert "Foe gets back up!" in body["message"] and "3 mana spent, 2 left" in body["message"]
    assert not sheet.is_downed(session.get_agent(foe.id))
    assert execution.executions_on(session, foe.id) == []
    assert book["item_id"] in [
        i["item_id"] for i in session.extensions["inventory"]["by_agent"][fighter.id]
    ]

    _set_hp(session, foe, 2)
    body = _fighter_turn(client, action="verb", verb="cure_wounds", target=foe.id)
    assert "Not enough mana: needs 3, you have 2" in body["message"]

    _set_hp(session, foe, 0, dead=True)
    body = _fighter_turn(client, action="verb", verb="cure_wounds", target=foe.id)
    assert "Foe is dead" in body["message"]


def _aoe_setup(client, monkeypatch):
    """Fighter (party) + Buddy (party) vs Foe + Goblin 2 (goblins), all close together."""
    fighter, foe = _setup_fighters(client)
    session = get_session()
    _no_llm(monkeypatch)
    put_initiative(session, enabled=False, order=[], index=0)
    buddy = create_agent(name="Buddy", position=(0, 1), personality=".")
    gob2 = create_agent(name="Goblin 2", position=(2, 1), personality=".")
    far = create_agent(name="Far Goblin", position=(4, 4), personality=".")
    body = _start_with_teams(
        client,
        {
            fighter.id: "party",
            buddy.id: "party",
            foe.id: "goblins",
            gob2.id: "goblins",
            far.id: "goblins",
        },
    )
    assert body["ok"], body
    put_initiative(
        session, enabled=True, order=[fighter.id, foe.id, buddy.id, gob2.id, far.id], index=0
    )
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    for a in (fighter, buddy, foe, gob2, far):
        _set_hp(session, a, 10)
    return session, fighter, buddy, foe, gob2, far


def _hp(session, agent):
    from studio_plugin_rpg.combat import sheet

    return sheet.get_hp_block(session.get_agent(agent.id))["hp"]


def test_fire_wand_area_hits_enemies_only_and_costs_mana(client, monkeypatch):
    session, fighter, buddy, foe, gob2, far = _aoe_setup(client, monkeypatch)
    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice.random, "randint", lambda a, b: 1)  # 3d6=3, saves fail
    _grant(client, session, fighter, "rpg-fire-wand")
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    blob = json.loads(session.get_agent(fighter.id).private_data)
    blob["resources_plugin"] = {"mana": {"current": 4, "max": 10}}
    blob["skills_plugin"] = {"skills": {"arcane magic": 1}}
    session.set_entity_private_data(fighter.id, json.dumps(blob))

    from studio_plugin_rpg.combat import prompt

    text = prompt.format_combat_prompt(session, session.get_agent(fighter.id))
    assert '"verb": "fireball"' in text and "DEX save DC 13 for half" in text
    seat = client.post("/api/seats", json={"agent_id": fighter.id}).json()
    view = client.get(
        "/api/player/view", headers={"Authorization": f"Bearer {seat['token']}"}
    ).json()
    labels = [r["label"] for r in view["assist"]]
    assert "Fireball (Fire wand) at Foe" in labels
    assert not any("at Buddy" in label for label in labels)

    body = _fighter_turn(client, action="verb", verb="fireball", target=foe.id)
    assert body["ok"], body
    assert "3 mana spent, 1 left" in body["message"]
    assert _hp(session, foe) == 7 and _hp(session, gob2) == 7  # both in the 1-tile area
    assert _hp(session, buddy) == 10 and _hp(session, fighter) == 10  # allies spared
    assert _hp(session, far) == 10  # out of the area

    put_initiative(session, enabled=True, order=[fighter.id, foe.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    body = _fighter_turn(client, action="verb", verb="fireball", target=foe.id)
    assert "Not enough mana" in body["message"]


def test_firebomb_hits_allies_saves_halve_and_it_is_used_up(client, monkeypatch):
    session, fighter, buddy, foe, gob2, far = _aoe_setup(client, monkeypatch)
    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice.random, "randint", lambda a, b: b)  # 2d6=12, saves pass
    _grant(client, session, fighter, "rpg-firebomb")
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    body = _fighter_turn(client, action="verb", verb="throw", target=buddy.id)
    assert body["ok"], body
    # Aimed at Buddy (radius 1, hits allies): Fighter, Buddy and Foe (1,0) are caught.
    assert _hp(session, buddy) == 4 and _hp(session, fighter) == 4 and _hp(session, foe) == 4
    assert "half" in body["message"]
    assert session.extensions["inventory"]["by_agent"][fighter.id] == []


def test_area_heal_heals_allies_not_enemies_and_downed_rejoin_turn_order(client, monkeypatch):
    session, fighter, buddy, foe, gob2, far = _aoe_setup(client, monkeypatch)
    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice.random, "randint", lambda a, b: 2)
    _grant(client, session, fighter, "rpg-healing-potion")
    items = session.extensions["inventory"]["by_agent"][fighter.id]
    items[0]["actions"]["drink"]["handler_params"].update({"area_radius": "2", "use_up": "no"})
    from studio_plugin_rpg.inventory import state as inv_state

    inv_state.set_agent_items(session, fighter.id, items)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    _set_hp(session, fighter, 5)
    _set_hp(session, foe, 5)
    from backend.initiative import remove_agent

    _set_hp(session, buddy, 0)
    remove_agent(session, buddy.id)  # going down takes you out of the turn order
    body = _fighter_turn(client, action="verb", verb="drink", target=fighter.id)
    assert body["ok"], body
    assert _hp(session, fighter) == 10  # 5 + 6 healed, capped at max
    assert _hp(session, buddy) == 6 and _hp(session, foe) == 5  # enemy not healed
    assert "Buddy gets back up!" in body["message"]
    assert buddy.id in get_initiative_state(session)["order"]


def test_blank_team_is_remembered_and_side_down_is_announced(client, monkeypatch):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    _no_llm(monkeypatch)
    put_initiative(session, enabled=False, order=[], index=0)
    captive = create_agent(name="Captive", position=(3, 3), personality=".")
    body = _start_with_teams(client, {fighter.id: "party", foe.id: "goblins", captive.id: ""})
    assert body["ok"], body
    from studio_plugin_rpg.combat import teams

    assert teams.saved_team(session.get_agent(captive.id)) == "none"
    # Next fight: the captive's box starts blank.
    assert teams.default_team(session.get_agent(captive.id)) == ""

    import studio_plugin_rpg.combat.dice as combat_dice

    monkeypatch.setattr(combat_dice, "roll_d20", lambda rng=None: 20)
    _set_hp(session, foe, 1)
    put_initiative(session, enabled=True, order=[fighter.id, foe.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    _fighter_turn(client, action="verb", verb="unarmed", target=foe.id)
    assert "[Combat] Everyone on the goblins side is down." in _events(session)


def test_firebomb_prompt_warns_about_hitting_yourself(client, monkeypatch):
    session, fighter, buddy, foe, gob2, far = _aoe_setup(client, monkeypatch)
    _grant(client, session, fighter, "rpg-firebomb")
    from studio_plugin_rpg.combat import prompt

    text = prompt.format_combat_prompt(session, session.get_agent(fighter.id))
    assert "you are hit too unless you are more than 1 tiles from the target" in text


def test_items_with_a_skill_requirement_only_work_for_the_trained(client, monkeypatch):
    """A goblin that loots prayer beads or a fire wand cannot use them."""
    session, fighter, buddy, foe, gob2, far = _aoe_setup(client, monkeypatch)
    wand = _grant(client, session, foe, "rpg-fire-wand")
    beads = _grant(client, session, foe, "rpg-healing-potion")
    items = session.extensions["inventory"]["by_agent"][foe.id]
    items[-1]["name"] = "Prayer beads"
    items[-1]["actions"]["drink"]["handler_params"].update(
        {"requires_skill": "Divine Magic 1", "use_up": "no"}
    )
    from studio_plugin_rpg.inventory import state as inv_state

    inv_state.set_agent_items(session, foe.id, items)
    del wand, beads
    _set_hp(session, foe, 3)
    from studio_plugin_rpg.combat import prompt

    text = prompt.format_combat_prompt(session, session.get_agent(foe.id))
    assert '"verb": "fireball"' not in text and '"verb": "drink"' not in text

    put_initiative(session, enabled=True, order=[foe.id, fighter.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": foe.id})
    edit_agent(foe.id, is_player=True)
    res = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Heal.",
                "action": "verb",
                "verb": "drink",
                "target": foe.id,
            }
        },
    ).json()
    assert "don't know how to use Prayer beads (needs divine magic 1)" in json.dumps(res)
    put_initiative(session, enabled=True, order=[foe.id, fighter.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": foe.id})
    res = client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {
                "reasoning": "Burn.",
                "action": "verb",
                "verb": "fireball",
                "target": fighter.id,
            }
        },
    ).json()
    assert "needs arcane magic 1" in json.dumps(res)

    # Trained (any capitalisation): it works, and the AI is told about it.
    blob = json.loads(session.get_agent(foe.id).private_data)
    blob["skills_plugin"] = {"skills": {"divine magic": 2}}
    session.set_entity_private_data(foe.id, json.dumps(blob))
    text = prompt.format_combat_prompt(session, session.get_agent(foe.id))
    assert '"verb": "drink"' in text and '"verb": "fireball"' not in text


def test_weapon_attack_and_rope_can_require_a_skill(client, monkeypatch):
    fighter, foe = _setup_fighters(client)
    session = get_session()
    _no_llm(monkeypatch)
    put_initiative(session, enabled=False, order=[], index=0)
    sword = _grant(client, session, fighter, "rpg-longsword")
    client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "equip_item", "params": {"item_id": sword["item_id"]}},
    )
    from studio_plugin_rpg.inventory import state as inv_state

    # Give the sword a second, trained-only attack: "riposte" needs swordplay 2.
    items = session.extensions["inventory"]["by_agent"][fighter.id]
    sw = next(i for i in items if i["item_id"] == sword["item_id"])
    (basic_name,) = [n for n, a in sw["actions"].items() if a.get("handler_id") == "combat_attack"]
    special = json.loads(json.dumps(sw["actions"][basic_name]))
    special["handler_params"]["requires_skill"] = "swordplay 2"
    sw["actions"]["riposte"] = special
    inv_state.set_agent_items(session, fighter.id, items)
    assert _start_with_teams(client, {fighter.id: "party", foe.id: "goblins"})["ok"]
    put_initiative(session, enabled=True, order=[fighter.id, foe.id], index=0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})

    from studio_plugin_rpg.combat import attack, prompt

    me = session.get_agent(fighter.id)
    assert attack.weapon_verbs_for_agent(session, me) == [basic_name]
    assert "riposte" not in prompt.format_combat_prompt(session, me)
    body = _fighter_turn(client, action="verb", verb="riposte", target=foe.id)
    assert "needs swordplay 2" in body["message"]

    blob = json.loads(me.private_data)
    blob["skills_plugin"] = {"skills": {"Swordplay": 2}}
    session.set_entity_private_data(fighter.id, json.dumps(blob))
    assert "riposte" in attack.weapon_verbs_for_agent(session, session.get_agent(fighter.id))

    # A weapon whose only attack needs a skill: untrained wielders fight unarmed.
    sw["actions"].pop("riposte")
    sw["actions"][basic_name]["handler_params"]["requires_skill"] = "polearms 1"
    inv_state.set_agent_items(session, fighter.id, items)
    assert attack.weapon_verbs_for_agent(session, session.get_agent(fighter.id)) == ["unarmed"]

    # Rope: tie_up can need a skill too.
    rope = _grant(client, session, foe, "rpg-rope")
    gob_items = session.extensions["inventory"]["by_agent"][foe.id]
    next(i for i in gob_items if i["item_id"] == rope["item_id"])["actions"]["tie_up"][
        "handler_params"
    ]["requires_skill"] = "rope use 1"
    inv_state.set_agent_items(session, foe.id, gob_items)
    from studio_plugin_rpg import conditions

    lines = conditions.condition_prompt_lines(session, session.get_agent(foe.id))
    assert not any("tie_up" in line for line in lines)


# --- search and loot -------------------------------------------------------------


def _loot_setup(client, monkeypatch):
    """Foe (downed) wields a longsword and carries a healing potion; Fighter is next to it."""
    fighter, foe = _setup_fighters(client)
    session = get_session()
    _no_llm(monkeypatch)
    put_initiative(session, enabled=False, order=[], index=0)
    sword = _grant(client, session, foe, "rpg-longsword")
    potion = _grant(client, session, foe, "rpg-healing-potion")
    client.post(
        "/api/plugins/rpg/action",
        json={"action_id": "equip_item", "params": {"item_id": sword["item_id"]}},
    )
    _set_hp(session, foe, 0)
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    return session, fighter, foe, sword, potion


def _view(client, agent):
    seat = client.post("/api/seats", json={"agent_id": agent.id}).json()
    return client.get(
        "/api/player/view", headers={"Authorization": f"Bearer {seat['token']}"}
    ).json()


def test_equipment_is_visible_but_carried_items_need_a_search(client, monkeypatch):
    session, fighter, foe, sword, potion = _loot_setup(client, monkeypatch)
    from studio_plugin_rpg.combat import loot, prompt

    me = session.get_agent(fighter.id)
    text = prompt.format_combat_prompt(session, me)
    assert f"- Foe ({foe.id}): wielding Longsword; downed; not searched yet" in text
    assert "Healing potion" not in text
    assert "wielding Longsword" in loot.gear_text(session, session.get_agent(foe.id))

    rows = [(r["label"], r.get("target")) for r in _view(client, me)["assist"] if r["id"] == foe.id]
    assert ("Search Foe", foe.id) in rows
    assert ("Loot Longsword (equipped)", f"{foe.id} {sword['item_id']}") in rows
    assert ("Loot something (unsearched)", f"{foe.id} something") in rows
    assert not any("Healing potion" in label for label, _ in rows)

    body = _fighter_turn(client, action="verb", verb="search", target=foe.id)
    assert "You search Foe and find: Longsword (equipped)" in body["message"], body
    assert "Healing potion" in body["message"]
    assert "Fighter searches Foe." in session.get_agent(fighter.id).passive_result
    text = prompt.format_combat_prompt(session, session.get_agent(fighter.id))
    assert "you searched them: Longsword (equipped)" in text and "Healing potion" in text

    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    body = _fighter_turn(client, action="verb", verb="loot", target=f"{foe.id} {potion['item_id']}")
    assert f"You take Healing potion ({potion['item_id']}) from Foe." in body["message"], body
    inv = session.extensions["inventory"]["by_agent"]
    assert potion["item_id"] in [i["item_id"] for i in inv[fighter.id]]
    assert potion["item_id"] not in [i["item_id"] for i in inv[foe.id]]
    assert "Fighter takes Healing potion from Foe." in session.get_agent(fighter.id).passive_result

    # Undo puts it back.
    assert client.post("/api/turn/undo").json()["ok"]
    session = get_session()  # undo restores a saved copy of the session
    inv = session.extensions["inventory"]["by_agent"]
    assert potion["item_id"] in [i["item_id"] for i in inv[foe.id]]

    # Equipped gear comes off the body.
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    body = _fighter_turn(client, action="verb", verb="loot", target=f"{foe.id} {sword['item_id']}")
    assert "You take Longsword" in body["message"], body
    from studio_plugin_rpg.combat import state as combat_state

    assert combat_state.get_equipped_weapon_id(session, foe.id) is None
    assert "wielding" not in loot.gear_text(session, session.get_agent(foe.id))


def test_unsearched_loot_grabs_something_random(client, monkeypatch):
    session, fighter, foe, sword, potion = _loot_setup(client, monkeypatch)
    from studio_plugin_rpg.combat import loot

    monkeypatch.setattr(loot.random, "choice", lambda items: items[-1])
    body = _fighter_turn(client, action="verb", verb="loot", target=f"{foe.id} something")
    assert "rummage through Foe's things and come away with Healing potion" in body["message"]
    step = session.get_agent(fighter.id).memory.turns[-1].steps[-1]
    if hasattr(step, "fact"):  # engine with action facts
        assert step.fact is True
        assert step.about == (fighter.id, foe.id)
    # Guessing a hidden item's id without searching is still a blind grab.
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    monkeypatch.setattr(loot.random, "choice", lambda items: items[0])
    body = _fighter_turn(client, action="verb", verb="loot", target=f"{foe.id} obj_made_up")
    assert "rummage" in body["message"] and "Longsword" in body["message"]


def test_who_can_be_searched(client, monkeypatch):
    session, fighter, foe, sword, potion = _loot_setup(client, monkeypatch)
    from studio_plugin_rpg import conditions
    from studio_plugin_rpg.combat import loot, teams

    me = session.get_agent(fighter.id)
    _set_hp(session, foe, 5)  # back on its feet
    assert "still on their feet" in loot.target_problem(session, me, session.get_agent(foe.id))

    conditions.apply_condition(session, session.get_agent(foe.id), conditions.ROOTED, 0)
    assert "still on their feet" in loot.target_problem(session, me, session.get_agent(foe.id))
    conditions.apply_condition(session, session.get_agent(foe.id), conditions.ROOTED, 0, untie=True)
    assert loot.target_problem(session, me, session.get_agent(foe.id)) is None  # tied up
    conditions.clear_condition(session, session.get_agent(foe.id), conditions.ROOTED)
    conditions.apply_condition(session, session.get_agent(foe.id), conditions.STUNNED, 1)
    assert loot.target_problem(session, me, session.get_agent(foe.id)) is None
    assert "cannot search yourself" in loot.target_problem(session, me, me)

    # A team whose surrender was accepted keeps its gear while the fight lasts.
    conditions.clear_condition(session, session.get_agent(foe.id), conditions.STUNNED)
    _set_hp(session, foe, 5)
    assert _start_with_teams(client, {fighter.id: "party", foe.id: "goblins"})["ok"]
    _set_hp(session, foe, 0)
    teams.add_truce(session, "party", "goblins")
    assert "surrendered" in loot.target_problem(session, me, session.get_agent(foe.id))
    # Allies can be looted (grab a fallen friend's potion).
    teams.set_fight_teams(session, {fighter.id: "party", foe.id: "party"})
    assert loot.target_problem(session, me, session.get_agent(foe.id)) is None


def test_bystanders_talk_but_cannot_attack_or_be_attacked(client):
    """A caged captive with no team gets turns to talk; nobody can hit them, they hit nobody."""
    fighter, foe = _setup_fighters(client)
    session = get_session()
    put_initiative(session, enabled=False, order=[], index=0)
    captive = create_agent(name="Captive", position=(0, 1), personality=".", is_player=True)
    body = _start_with_teams(
        client, {fighter.id: "party", foe.id: "goblins", captive.id: "", "agent_01": ""}
    )
    assert body["ok"] is True, body
    from studio_plugin_rpg.combat import attack, prompt, teams

    assert attack.is_bystander(session, captive.id)
    assert not attack.is_bystander(session, foe.id)
    assert captive.id not in teams.fight_teams(session)

    # Nobody can attack the captive (they stand right next to the fighter).
    assert attack.can_be_attacked(session, session.get_agent(captive.id)) == (
        "Captive is not in the fight."
    )
    foe_prompt = prompt.format_combat_prompt(session, session.get_agent(foe.id))
    assert f"({captive.id})" not in foe_prompt.split("Combatants")[1].split("Combat is active")[0]

    # The captive's own turn: talking works, the attack and the move are dropped.
    order = get_initiative_state(session)["order"]
    put_initiative(session, index=order.index(captive.id))
    client.post("/api/active-agent", json={"name_or_id": captive.id})
    turn = _fighter_turn(
        client, say="Help me!", move="3,3", action="verb", verb="unarmed", target=fighter.id
    )
    assert 'You said: "Help me!"' in turn["message"], turn
    assert "not part of this fight" in turn["message"]
    assert session.get_agent(captive.id).position == (0, 1)
    hp = json.loads(session.get_agent(fighter.id).private_data)["combat_plugin"]["hp"]
    assert hp == 10
    assert attack.can_attack(session, captive.id).startswith("You are not part of this fight")

    text = prompt.format_combat_prompt(session, session.get_agent(captive.id))
    assert "You are not part of this fight." in text
    assert "Attack actions" not in text

    # Their side is never "down" because of them: a lone captive doesn't keep a team alive.
    assert teams.members(session, "party") == [fighter.id]


def _down_foe_with_a_punch(client, session, monkeypatch, fighter, foe, traits):
    import studio_plugin_rpg.combat.dice as combat_dice

    session.set_entity_private_data(
        fighter.id, json.dumps({"combat_plugin": {"hp": 10, "max_hp": 10, "traits": traits}})
    )
    monkeypatch.setattr(combat_dice, "roll_d20", lambda rng=None: 20)
    monkeypatch.setattr(
        combat_dice,
        "roll_damage",
        lambda expr, rng=None: {
            "expr": expr,
            "rolls": [9],
            "modifier": 0,
            "total": 9,
            "detail": "1d4=9",
        },
    )
    order = get_initiative_state(session)["order"]
    put_initiative(session, index=order.index(fighter.id))
    client.post("/api/active-agent", json={"name_or_id": fighter.id})
    return _fighter_turn(client, action="verb", verb="unarmed", target=foe.id)


def test_fight_ends_by_itself_when_a_side_is_all_down(client, monkeypatch):
    session, fighter, foe, gob2 = _lethal_setup(client, monkeypatch, foe_hp=3)
    hit = _down_foe_with_a_punch(client, session, monkeypatch, fighter, foe, traits=[])
    assert "Foe is downed" in hit["message"], hit
    events = _events(session)
    assert "[Combat] Everyone on the goblins side is down." in events
    assert events[-1] == "[Combat End] Combat is over."
    from backend.initiative import initiative_enabled

    assert session.get_extension("combat")["active"] is False
    assert initiative_enabled(session) is False


def _fight_won(session):
    """Run the after-turn check that ends a won fight."""
    import studio_plugin_rpg.combat as combat_pkg

    combat_pkg._end_when_won(session, None)


def _ai_answers(monkeypatch, finish, say=""):
    from studio_plugin_rpg.combat import lethal

    seen = {}

    def fake(session_, killer, victims):
        seen["killer"], seen["victims"] = killer.name, sorted(v.name for v in victims)
        return lethal.LethalReply(reasoning="They know my face.", say=say, finish=finish)

    monkeypatch.setattr(lethal, "ask_ai", fake)
    return seen


def test_lethal_ai_winner_finishes_the_downed_in_character(client, monkeypatch):
    session, fighter, foe, gob2 = _lethal_setup(client, monkeypatch)
    from studio_plugin_rpg.combat import sheet

    edit_agent(fighter.id, is_player=False)
    seen = _ai_answers(monkeypatch, True, say="No witnesses.")
    _fight_won(session)
    assert seen == {"killer": "Fighter", "victims": ["Foe", "Goblin 2"]}
    assert sheet.is_dead(session.get_agent(foe.id)) and sheet.is_dead(session.get_agent(gob2.id))
    events = _events(session)
    assert any("Fighter finishes off" in e and 'says: "No witnesses."' in e for e in events)
    assert not any("They know my face" in e for e in events)  # reasoning stays private
    assert events[-1] == "[Combat End] Combat is over."


def test_lethal_ai_winner_can_spare_them(client, monkeypatch):
    session, fighter, foe, gob2 = _lethal_setup(client, monkeypatch)
    from studio_plugin_rpg.combat import sheet

    edit_agent(fighter.id, is_player=False)
    _ai_answers(monkeypatch, False, say="Tie them up.")
    _fight_won(session)
    assert not sheet.is_dead(session.get_agent(foe.id))
    assert any(
        e.startswith("[Lethal] Fighter spares") and "Tie them up." in e for e in _events(session)
    )
    assert session.get_extension("combat")["active"] is False


def test_lethal_without_an_llm_falls_back_to_the_trait(client, monkeypatch):
    session, fighter, foe, gob2 = _lethal_setup(client, monkeypatch)
    from studio_plugin_rpg.combat import lethal, sheet

    edit_agent(fighter.id, is_player=False)

    def boom(*_a):
        raise RuntimeError("no key")

    monkeypatch.setattr(lethal, "ask_ai", boom)
    _fight_won(session)
    assert sheet.is_dead(session.get_agent(foe.id))


def test_lethal_player_winner_is_asked_and_gm_can_answer(client, monkeypatch):
    session, fighter, foe, gob2 = _lethal_setup(client, monkeypatch)  # Fighter is a player
    from studio_plugin_rpg.combat import sheet

    _fight_won(session)
    assert session.get_extension("combat")["active"] is False  # the fight still ends
    assert not sheet.is_dead(session.get_agent(foe.id))

    # The player sees it in the join client...
    seat = client.post("/api/seats", json={"agent_id": fighter.id}).json()
    auth = {"Authorization": f"Bearer {seat['token']}"}
    (question,) = client.get("/api/player/view", headers=auth).json()["questions"]
    assert "at your mercy" in question["text"]
    # ...and the GM sees the same question on the main screen.
    (gm_q,) = client.get("/api/questions").json()["questions"]
    assert gm_q["agent_name"] == "Fighter" and gm_q["id"] == question["id"]
    assert "at Fighter's mercy" in gm_q["gm_text"] and "your" not in gm_q["gm_text"]

    body = client.post(
        "/api/questions/answer",
        json={
            "agent_id": fighter.id,
            "plugin_id": gm_q["plugin_id"],
            "question_id": gm_q["id"],
            "option": "spare",
        },
    ).json()
    assert body["ok"], body
    assert "Fighter spares" in body["message"]
    assert not sheet.is_dead(session.get_agent(foe.id))
    assert client.get("/api/questions").json()["questions"] == []


def test_lethal_question_goes_away_if_the_downed_are_healed(client, monkeypatch):
    session, fighter, foe, gob2 = _lethal_setup(client, monkeypatch)
    _fight_won(session)
    for victim in (foe, gob2):
        session.set_entity_private_data(
            victim.id, json.dumps({"combat_plugin": {"hp": 4, "max_hp": 10}})
        )
    assert client.get("/api/questions").json()["questions"] == []


def test_a_new_fight_drops_an_old_lethal_question(client, monkeypatch):
    session, fighter, foe, gob2 = _lethal_setup(client, monkeypatch)
    _fight_won(session)
    assert client.get("/api/questions").json()["questions"]
    _start_with_teams(client, {fighter.id: "party", foe.id: "goblins", gob2.id: "goblins"})
    assert client.get("/api/questions").json()["questions"] == []


def test_heal_uses_the_gms_own_result_text_but_not_the_dialog_default(client, monkeypatch):
    """Result / Passive in Manage actions now count for heals (before: ignored)."""
    from campaign_rpg_engine.action_outcome import ActionOutcome
    from studio_plugin_rpg.combat import handlers

    base = ActionOutcome(result="You heal: +3 HP.", passive_result="Ana heals: +3 HP.")

    class Act:
        result = "You press the beads to {target}'s brow."
        passive_result = "{actor} murmurs a prayer."

    out = handlers.with_flavor(Act(), base, actor="Ana", target="Bran")
    assert out.result == "You press the beads to Bran's brow. You heal: +3 HP."
    assert out.passive_result == "Ana murmurs a prayer. Ana heals: +3 HP."

    class Default:
        result = "You interact with it."
        passive_result = "{actor} interacts with it."

    assert handlers.with_flavor(Default(), base, actor="Ana", target="Bran") is base


def test_undo_takes_back_a_turn_that_ended_the_fight(client, monkeypatch):
    """Undo after the winning blow: the fight and turn order come back, the question goes."""
    session, fighter, foe, gob2 = _lethal_setup(client, monkeypatch, foe_hp=3)
    from backend.initiative import initiative_enabled
    from studio_plugin_rpg.combat import sheet

    hit = _down_foe_with_a_punch(client, session, monkeypatch, fighter, foe, traits=["lethal"])
    assert "Foe is downed" in hit["message"], hit
    assert session.get_extension("combat")["active"] is False
    assert client.get("/api/questions").json()["questions"]  # Lethal: finish them off?

    assert client.post("/api/turn/undo").json()["ok"] is True
    session = get_session()
    assert session.get_extension("combat")["active"] is True
    assert initiative_enabled(session) is True
    assert sheet.get_hp_block(session.get_agent(foe.id))["hp"] == 3
    assert client.get("/api/questions").json()["questions"] == []


def test_witnessed_attack_text_has_no_dice_math():
    """Witnesses see "Goblin 3 hits Bran", not the roll math; the attacker still sees it."""
    from studio_plugin_rpg.combat import handlers

    class Act:
        handler_params = {"miss_passive": "{actor} misses {target} ({attack_detail})."}
        result = "You stab {target} ({attack_detail}); damage {damage_detail}."
        passive_result = (
            "{actor} stabs {target} [{attack_roll} vs AC {target_ac}] ({damage_detail})."
        )

    common = dict(
        action=Act(),
        actor_name="Goblin 3",
        target_name="Bran",
        action_name="thrust",
        weapon_name="Spear",
        attack_roll=13,
        attack_bonus=-1,
        attack_total=12,
        target_ac=11,
        attack_detail="d20=13+STR-1=12 vs AC 11",
    )
    hit = handlers.format_attack_outcome(
        hit=True, damage_detail="1d6=4", damage_total=4, target_hp=6, **common
    )
    assert hit.passive_result == "Goblin 3 stabs Bran."
    assert "d20=13" in hit.result and "1d6=4" in hit.result

    miss = handlers.format_attack_outcome(hit=False, **common)
    assert miss.passive_result == "Goblin 3 misses Bran."
    assert "d20=13" in miss.result


def test_strip_dice_math_keeps_the_outcome():
    from studio_plugin_rpg.combat import handlers

    assert (
        handlers.strip_dice_math("Goblin 3 hits Bran (d20=13+STR-1=12 vs AC 11) for 4 damage.")
        == "Goblin 3 hits Bran for 4 damage."
    )
    assert handlers.strip_dice_math("Ana saves (DEX save 9 vs DC 12).") == "Ana saves."
    assert handlers.strip_dice_math("Bran (the explorer) waves.") == "Bran (the explorer) waves."


class _FactSession:
    """Stand-in session that records emit_area_event calls."""

    def __init__(self, *, knows_facts: bool):
        self.calls = []
        self.knows_facts = knows_facts

    def get_agent(self, key):
        return object() if key.startswith("agent_") else None

    @property
    def emit_area_event(self):
        if self.knows_facts:

            def emit(text, *, agent_ids=None, fact=False, about=None):
                self.calls.append((text, fact, about))

        else:

            def emit(text, *, agent_ids=None):
                self.calls.append((text,))

        return emit


def test_emit_fact_marks_the_event_and_drops_unknown_agents():
    from studio_plugin_rpg.combat import state

    fake = _FactSession(knows_facts=True)
    state.emit_fact(fake, "[Downed] Bran is downed.", about=["agent_02", "gone", ""])
    assert fake.calls == [("[Downed] Bran is downed.", True, ["agent_02"])]


def test_emit_fact_sends_a_plain_event_on_an_older_engine():
    from studio_plugin_rpg.combat import state

    fake = _FactSession(knows_facts=False)
    state.emit_fact(fake, "[Downed] Bran is downed.", about=["agent_02"])
    assert fake.calls == [("[Downed] Bran is downed.",)]
