"""RPG conditions: Rooted, Bound and Stunned with turn counts; untie; apply handlers."""

import json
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
def _fresh():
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
    c = TestClient(create_app())
    assert c.post("/api/plugins/rpg/enable").json()["ok"]
    return c


def _set(agent, **conditions):
    get_session().set_entity_private_data(
        agent.id, json.dumps({"rpg_conditions": conditions}) if conditions else ""
    )


def _conds(agent):
    from studio_plugin_rpg import conditions

    return conditions.get_conditions(get_session().get_agent(agent.id))


def _manual(client, agent, **turn):
    client.post("/api/active-agent", json={"name_or_id": agent.id})
    return client.post(
        "/api/turn/manual",
        json={
            "compound_turn": {"reasoning": "test", "action": "none", **turn},
            "agent_id": agent.id,
        },
    ).json()


def _player(name, pos):
    return create_agent(name=name, position=pos, personality=".", is_player=True)


def test_rooted_agent_cannot_move_but_can_speak(client):
    captive = _player("Mira", (2, 2))
    _set(captive, rooted={"turns": 0})
    body = _manual(client, captive, move="0,0", say="Help!")
    assert body["ok"] is True, body
    assert "rooted and cannot move" in body["message"]
    assert get_session().get_agent(captive.id).position == (2, 2)
    assert _conds(captive)["rooted"]["turns"] == 0, "0 = until removed, never counts down"


def test_free_agent_still_moves(client):
    hero = _player("Hero", (2, 2))
    _manual(client, hero, move="0,0")
    assert get_session().get_agent(hero.id).position == (0, 0)


def test_timed_root_counts_down_and_wears_off(client):
    hero = _player("Hero", (2, 2))
    _set(hero, rooted={"turns": 2})
    _manual(client, hero, move="0,0")
    assert get_session().get_agent(hero.id).position == (2, 2)
    assert _conds(hero)["rooted"]["turns"] == 1
    _manual(client, hero, move="0,0")
    assert get_session().get_agent(hero.id).position == (2, 2)
    assert "rooted" not in _conds(hero)
    _manual(client, hero, move="0,0")
    assert get_session().get_agent(hero.id).position == (0, 0)


def test_stunned_loses_whole_turn(client):
    hero = _player("Hero", (2, 2))
    _set(hero, stunned={"turns": 1})
    body = _manual(client, hero, move="0,0", say="I act!")
    assert body["ok"] is True, body
    assert body["message"] == "Hero is stunned and loses the turn."
    assert body["turn_overridden"] is True
    assert get_session().get_agent(hero.id).position == (2, 2)
    assert _conds(hero) == {}
    _manual(client, hero, move="0,0")
    assert get_session().get_agent(hero.id).position == (0, 0)


def test_stunned_ai_agent_skips_llm(client, monkeypatch):
    import backend.turn_runner as runner

    goblin = create_agent(name="Goblin", position=(1, 1), personality=".")
    _set(goblin, stunned={"turns": 0})

    def boom(prompt):
        raise AssertionError("LLM must not be called for a stunned agent")

    monkeypatch.setattr(runner, "get_compound_turn", boom)
    client.post("/api/active-agent", json={"name_or_id": goblin.id})
    body = client.post("/api/turn", json={"agent_id": goblin.id}).json()
    assert body["ok"] is True, body
    assert "stunned" in body["message"]
    assert _conds(goblin)["stunned"]["turns"] == 0


def test_rooted_agent_does_not_walk_to_reach_an_object(client):
    hero = _player("Hero", (0, 0))
    _set(hero, rooted={"turns": 0})
    chest = create_object(name="Chest", position=(4, 4))
    add_object_action(
        chest.id, ObjectAction(name="open", range=1, result="Opened.", passive_result="")
    )
    body = _manual(client, hero, action="interact", target=chest.id, verb="open")
    assert body["ok"] is True, body
    assert "out of reach" in body["message"]
    assert get_session().get_agent(hero.id).position == (0, 0)


def test_untie_verb_frees_neighbor_but_not_self(client):
    captive = _player("Mira", (2, 2))
    hero = _player("Hero", (1, 2))
    _set(captive, rooted={"turns": 0, "untie": True})
    selfish = _manual(client, captive, action="verb", verb="untie", target=captive.id)
    assert "rooted" in _conds(captive), selfish
    body = _manual(client, hero, action="verb", verb="untie", target=captive.id)
    assert body["ok"] is True, body
    assert _conds(captive) == {}


def test_untie_refused_for_magic_root(client):
    captive = _player("Mira", (2, 2))
    hero = _player("Hero", (1, 2))
    _set(captive, rooted={"turns": 0})
    _manual(client, hero, action="verb", verb="untie", target=captive.id)
    assert "rooted" in _conds(captive)


def test_untie_action_on_ropes_frees_captive_and_removes_ropes(client):
    captive = _player("Mira", (2, 2))
    _set(captive, rooted={"turns": 0})
    hero = _player("Hero", (1, 2))
    ropes = create_object(name="Ropes", position=(2, 1), blocks_movement=False)
    add_object_action(
        ropes.id,
        ObjectAction(
            name="untie",
            range=1,
            result="You cut Mira free.",
            passive_result="",
            handler_id="untie_agent",
            handler_params={"agent": "", "remove_object": "yes"},
        ),
    )
    body = _manual(client, hero, action="interact", target=ropes.id, verb="untie")
    assert body["ok"] is True, body
    assert _conds(captive) == {}
    assert get_session().find_object(ropes.id) is None


def test_bear_trap_roots_whoever_triggers_it_for_full_turns(client):
    hero = _player("Hero", (1, 0))
    trap = create_object(name="Bear trap", position=(1, 1), blocks_movement=False)
    add_object_action(
        trap.id,
        ObjectAction(
            name="step",
            range=1,
            result="Snap! The trap bites your leg.",
            passive_result="",
            handler_id="apply_condition",
            handler_params={"condition": "rooted", "turns": "2", "untie": "no"},
        ),
    )
    body = _manual(client, hero, action="interact", target=trap.id, verb="step")
    assert body["ok"] is True, body
    # Trap went off during Hero's own turn, so that turn does not count.
    assert _conds(hero)["rooted"]["turns"] == 2
    _manual(client, hero)
    assert _conds(hero)["rooted"]["turns"] == 2 - 1


def _give_rope(client, owner):
    from studio_plugin_rpg.inventory import state as inv

    inv.set_agent_items(
        get_session(),
        owner.id,
        [
            {
                "item_id": "obj_rope_01",
                "name": "Rope",
                "description": "Rough hemp rope.",
                "actions": {
                    "tie_up": {
                        "name": "tie_up",
                        "range": 1,
                        "result": "You bind {target} tight.",
                        "passive_result": "{actor} ties up {target}.",
                        "handler_id": "apply_condition_to_target",
                        "handler_params": {"condition": "rooted", "turns": "0", "untie": "yes"},
                    }
                },
            }
        ],
    )


def test_rope_ties_up_a_target_who_can_then_be_untied(client):
    goblin = _player("Goblin", (1, 1))
    captive = _player("Mira", (2, 1))
    _give_rope(client, goblin)
    body = _manual(client, goblin, action="verb", verb="tie_up", target=captive.id)
    assert body["ok"] is True, body
    assert _conds(captive)["rooted"] == {"turns": 0, "untie": True}
    from studio_plugin_rpg.combat import prompt as combat_prompt

    goblin_text = combat_prompt.format_combat_prompt(
        get_session(), get_session().get_agent(goblin.id)
    )
    assert '"verb": "untie", "target": "' + captive.id in goblin_text
    assert f"Mira ({captive.id}) is tied up." in goblin_text
    assert '"verb": "tie_up"' in goblin_text
    captive_text = combat_prompt.format_combat_prompt(
        get_session(), get_session().get_agent(captive.id)
    )
    assert "you are rooted (until someone frees you)" in captive_text
    assert '"verb": "untie"' not in captive_text


def test_rope_refused_on_healthy_target_during_combat(client):
    goblin = _player("Goblin", (1, 1))
    hero = _player("Hero", (2, 1))
    _give_rope(client, goblin)
    assert client.post(
        "/api/plugins/rpg/action", json={"action_id": "start_combat", "params": {}}
    ).json()["ok"]
    client.post("/api/active-agent", json={"name_or_id": goblin.id})
    from backend.initiative import put_initiative

    put_initiative(get_session(), enabled=True, order=[goblin.id, hero.id], index=0)
    _manual(client, goblin, action="verb", verb="tie_up", target=hero.id)
    assert _conds(hero) == {}


def test_weapon_on_hit_stun(client, monkeypatch):
    from studio_plugin_rpg.combat import handlers
    from studio_plugin_rpg.conditions import apply_condition, get_conditions

    class _Action:
        handler_params = {"on_hit_stun": "1", "on_hit_root": ""}

    assert handlers.on_hit_conditions(_Action()) == [("stunned", 1)]
    assert handlers.validate_combat_attack_params({"on_hit_root": "x"})
    hero = _player("Hero", (2, 1))
    apply_condition(get_session(), get_session().get_agent(hero.id), "rooted", 3)
    apply_condition(get_session(), get_session().get_agent(hero.id), "rooted", 1)
    assert get_conditions(get_session().get_agent(hero.id))["rooted"]["turns"] == 3, "longer wins"


def test_condition_form_section_round_trip(client):
    merged = client.post(
        "/api/entity-form-sections/merge",
        json={
            "kind": "agent",
            "private_data": "",
            "values": {
                "efs_rpg_condition_rooted": "0",
                "efs_rpg_condition_stunned": "",
                "efs_rpg_condition_rooted_untie": True,
            },
        },
    ).json()
    assert json.loads(merged["private_data"]) == {
        "rpg_conditions": {"rooted": {"turns": 0, "untie": True}}
    }
    cleared = client.post(
        "/api/entity-form-sections/merge",
        json={
            "kind": "agent",
            "private_data": merged["private_data"],
            "values": {"efs_rpg_condition_rooted": "", "efs_rpg_condition_stunned": ""},
        },
    ).json()
    assert cleared["private_data"] == ""


def test_everyone_in_area_sees_who_is_tied_up(client):
    from studio_plugin_rpg.combat import prompt as combat_prompt

    captive = _player("Mira", (0, 0))
    far = _player("Goblin", (4, 4))
    _set(captive, rooted={"turns": 0, "untie": True}, stunned={"turns": 1})
    text = combat_prompt.format_combat_prompt(get_session(), get_session().get_agent(far.id))
    assert f"Mira ({captive.id}) is tied up and stunned." in text
    assert '"verb": "untie"' not in text, "only someone next to her gets the untie hint"


def test_join_client_offers_untie_on_the_captive(client):
    """A human player can untie from the join client; the engine walks them over."""
    hero = _player("Bran", (0, 0))
    captive = _player("Mira", (4, 4))
    magic = _player("Rook", (4, 0))
    _set(captive, rooted={"turns": 0, "untie": True})
    _set(magic, rooted={"turns": 0})  # magic root: nothing to untie
    seat = client.post("/api/seats", json={"agent_id": hero.id}).json()
    view = client.get(
        "/api/player/view", headers={"Authorization": f"Bearer {seat['token']}"}
    ).json()
    rows = [
        (row["id"], row["label"], row["verbs"])
        for row in view["assist"]
        if row["id"] in (captive.id, magic.id) and "search" not in row["verbs"]
    ]
    assert rows == [(captive.id, "Untie Mira", ["untie"])]
    # A tied-up captive can also be searched; someone held by magic cannot.
    searchable = [r["id"] for r in view["assist"] if "search" in r["verbs"]]
    assert captive.id in searchable and magic.id not in searchable

    # The rooted captive is offered nothing (she cannot walk over to anyone).
    seat = client.post("/api/seats", json={"agent_id": captive.id}).json()
    view = client.get(
        "/api/player/view", headers={"Authorization": f"Bearer {seat['token']}"}
    ).json()
    assert not [row for row in view["assist"] if row.get("verbs") == ["untie"]]

    body = _manual(client, hero, action="verb", verb="untie", target=captive.id)
    assert body["ok"] is True, body
    assert "You untie Mira" in body["message"]
    assert _conds(captive) == {}


def test_bound_can_talk_and_emote_but_not_move_or_act(client):
    """Bound (Dave, Jan 1 2027): between rooted and stunned; can only talk."""
    patient = _player("Mira", (2, 2))
    _set(patient, bound={"turns": 0})
    _player("Surgeon", (1, 2))  # someone to hear her
    lever = create_object(name="Lever", position=(2, 3))
    add_object_action(
        lever.id, ObjectAction(name="pull", range=1, result="Pulled.", passive_result="")
    )
    body = _manual(
        client,
        patient,
        move="0,0",
        say="Easy there!",
        to=["everyone"],
        action="interact",
        target=lever.id,
        verb="pull",
    )
    assert body["ok"] is True, body
    assert "bound and can only talk" in body["message"]
    assert "Pulled." not in body["message"]
    assert "Easy there!" in body["message"]
    assert get_session().get_agent(patient.id).position == (2, 2)
    emote = _manual(client, patient, action="emote", target="everyone", verb="winces")
    assert emote["ok"] is True and "bound and can only talk" not in emote["message"], emote


def test_lifting_the_tree_frees_a_bound_person(client):
    captive = _player("Mira", (2, 2))
    _set(captive, bound={"turns": 0})
    hero = _player("Hero", (1, 1))
    tree = create_object(name="Tree", position=(2, 1))
    add_object_action(
        tree.id,
        ObjectAction(
            name="lift",
            range=1,
            result="Lifted.",
            passive_result="",
            handler_id="untie_agent",
            handler_params={"agent": "", "remove_object": "yes"},
        ),
    )
    _manual(client, hero, action="interact", target=tree.id, verb="lift")
    assert _conds(captive) == {}
