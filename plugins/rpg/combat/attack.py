"""Attack resolution, combat start/end, and downed handling."""

from __future__ import annotations

import random
import sys
from typing import Any

from campaign_rpg_engine.action_outcome import ActionOutcome
from campaign_rpg_engine.grid import chebyshev_distance

state = sys.modules["studio_plugin_rpg.combat.state"]
sheet = sys.modules["studio_plugin_rpg.combat.sheet"]
dice = sys.modules["studio_plugin_rpg.combat.dice"]
equip = sys.modules["studio_plugin_rpg.combat.equip"]

_REGISTERED_ATTACK_VERBS: set[str] = set()
_ATTACK_CTX = None
# Queued [Downed] narrator lines; flushed after the turn increments session_turn
# so history order is attack first, then downed (same session_turn as the attack).
# (session id, text, about ids or None). None = plain event; a list = engine fact.
_deferred_downed_events: list[tuple[int, str, list[str] | None]] = []


def _skills_sheet(agent) -> dict[str, Any]:
    skills_sheet = sys.modules.get("studio_plugin_rpg.skills.sheet")
    skills_dice = sys.modules.get("studio_plugin_rpg.skills.dice")
    if skills_sheet is not None:
        return skills_sheet.get_sheet(agent)
    if skills_dice is not None:
        return {"stats": skills_dice.normalize_stats(None), "skills": {}}
    return {
        "stats": {"STR": 10, "DEX": 10, "CON": 10, "INT": 10, "WIS": 10, "CHA": 10},
        "skills": {},
    }


def _stat_mod(stats: dict[str, int], stat: str) -> int:
    skills_dice = sys.modules.get("studio_plugin_rpg.skills.dice")
    score = int(stats.get(stat, 10))
    if skills_dice is not None:
        return skills_dice.stat_modifier(score)
    return (score - 10) // 2


def weapon_skill_bonus(skills: dict[str, int], tags: list[str]) -> tuple[str, int]:
    """Best skill that matches one of the weapon's tags: ``(skill name, level)``.

    A skill matches a tag when it is named the same, or the tag plus
    "weapon(s)": tag ``crude`` matches skills ``crude`` and ``crude weapons``.
    Only the best match counts, so several matching skills do not stack.
    Returns ``("", 0)`` when nothing matches.
    """
    best_name, best = "", 0
    wanted = set()
    for tag in tags or []:
        wanted.update({tag, f"{tag} weapon", f"{tag} weapons"})
    for name, level in (skills or {}).items():
        key = " ".join(str(name).strip().lower().split())
        try:
            value = int(level)
        except (TypeError, ValueError):
            continue
        if key in wanted and (not best_name or value > best):
            best_name, best = str(name).strip(), value
    return best_name, best


def agent_in_initiative(session, agent_id: str) -> bool:
    from backend.initiative import get_initiative_state, initiative_enabled

    if not initiative_enabled(session):
        return False
    order = get_initiative_state(session).get("order") or []
    return agent_id in order


def in_fight(session, agent_id: str) -> bool:
    """In the turn order *and* on a side. Bystanders take turns but do not fight."""
    if not agent_in_initiative(session, agent_id):
        return False
    teams_mod = sys.modules.get("studio_plugin_rpg.combat.teams")
    if teams_mod is None or not teams_mod.fight_teams(session):
        return True  # fights from before teams existed: everyone in the order fights
    return bool(teams_mod.team_of(session, agent_id))


def is_bystander(session, agent_id: str) -> bool:
    """Watching the fight: gets a turn to talk, cannot attack or be attacked."""
    return (
        state.combat_active(session)
        and agent_in_initiative(session, agent_id)
        and not in_fight(session, agent_id)
    )


BYSTANDER_NOTE = "is not part of this fight and can only talk, emote and look"


def bystander_turn_filter(session, agent, turn):
    """A bystander's turn keeps say / shout / emote / look / listen; moving and acting are dropped."""
    if not is_bystander(session, agent.id):
        return turn, None
    update: dict[str, Any] = {}
    if (getattr(turn, "move", None) or "").strip():
        update["move"] = None
    if getattr(turn, "action", "none") not in ("none", "emote", "listen"):
        update.update({"action": "none", "target": None, "verb": None})
    if not update:
        return turn, None
    return turn.model_copy(update=update), f"{agent.name} {BYSTANDER_NOTE}."


def can_attack(session, agent_id: str) -> str | None:
    """Return an error message if *agent_id* cannot attack, else None."""
    if not state.plugin_enabled(session):
        return "RPG plugin is not enabled."
    if not state.combat_active(session):
        return "You cannot attack outside of combat."
    if is_bystander(session, agent_id):
        return "You are not part of this fight; you can talk, but not attack."
    if not in_fight(session, agent_id):
        return "You are not in the initiative order."
    return None


def can_be_attacked(session, target) -> str | None:
    """Return an error if *target* is not a valid combat attack target."""
    if target is None:
        return "No target."
    if sheet.is_dead(target):
        return f"{target.name} is dead."
    block = sheet.get_hp_block(target)
    hp = block.get("hp")
    if hp is not None and int(hp) <= 0:
        return f"{target.name} is downed and cannot be attacked."
    if not in_fight(session, target.id):
        return f"{target.name} is not in the fight."
    return None


def truce_problem(session, attacker, target) -> str | None:
    """Teams with an accepted surrender between them do not fight."""
    teams_mod = sys.modules.get("studio_plugin_rpg.combat.teams")
    if teams_mod is None:
        return None
    if teams_mod.relation(session, attacker.id, target.id) == "truce":
        return f"Your side accepted a surrender from {target.name}'s side; you do not fight them."
    return None


def attackable_agents_in_area(session, agent, area) -> list:
    """Other agents in *area* who are valid attack targets right now."""
    if area is None:
        return []
    out = []
    for other in area.agents:
        if other.id == agent.id:
            continue
        if can_be_attacked(session, other) is None and truce_problem(session, agent, other) is None:
            out.append(other)
    return out


def attack_profile_for_agent(session, agent) -> dict[str, Any]:
    weapon = equip.get_equipped_weapon(session, agent)
    if weapon is not None:
        return weapon
    return sheet.unarmed_profile()


def _equipped_weapon_item(session, agent) -> dict[str, Any] | None:
    profile = attack_profile_for_agent(session, agent)
    item_id = profile.get("item_id")
    if not item_id:
        return None
    inv = sys.modules.get("studio_plugin_rpg.inventory.state")
    if inv is None:
        return None
    items, index = inv.find_item(session, agent.id, str(item_id))
    if index is None:
        return None
    return items[index]


def blocked_weapon_verbs(session, agent) -> dict[str, str]:
    """Attack actions on the equipped weapon this agent lacks the skill for: verb -> why."""
    handlers = sys.modules.get("studio_plugin_rpg.combat.handlers")
    requirements = sys.modules.get("studio_plugin_rpg.combat.requirements")
    if handlers is None or requirements is None:
        return {}
    if equip.get_equipped_weapon(session, agent) is None:
        return {}
    item = _equipped_weapon_item(session, agent)
    out = {}
    for name in handlers.combat_attack_action_names(item):
        why = requirements.action_problem(
            agent, item, handlers.find_combat_attack_action(item, name)
        )
        if why:
            out[name] = why
    return out


def weapon_verbs_for_agent(session, agent) -> list[str]:
    """Allowed attack verb names for the agent's current weapon (or unarmed).

    Attack actions that need a skill the agent lacks are left out; if that
    leaves nothing, the agent fights unarmed.
    """
    if equip.get_equipped_weapon(session, agent) is None:
        return [sheet.UNARMED_ACTION]
    handlers = sys.modules.get("studio_plugin_rpg.combat.handlers")
    item = _equipped_weapon_item(session, agent)
    profile = attack_profile_for_agent(session, agent)
    if handlers is None:
        if profile.get("action"):
            return [str(profile["action"])]
        return []
    blocked = blocked_weapon_verbs(session, agent)
    verbs = [v for v in handlers.weapon_attack_verbs(item, profile) if v not in blocked]
    if not verbs and blocked:
        return [sheet.UNARMED_ACTION]
    return verbs


def ensure_attack_verb(ctx, action_name: str) -> None:
    global _ATTACK_CTX
    _ATTACK_CTX = ctx
    name = (action_name or "").strip()
    if not name:
        return
    if name in (equip._EQUIP_VERB, equip._UNEQUIP_VERB):
        return
    _REGISTERED_ATTACK_VERBS.add(name)

    def validate_turn(turn):
        target = (turn.target or "").strip()
        if not target:
            return f"ERR:INVALID_TARGET: {name} requires target agent id"
        if not target.startswith("agent_"):
            return f"ERR:INVALID_TARGET: {name} target must be an agent id (agent_*)"
        return None

    def path_target(turn):
        return (turn.target or "").strip() or None

    def path_range(session, agent, area, turn):
        del area, turn
        conditions = sys.modules.get("studio_plugin_rpg.conditions")
        if conditions is not None and conditions.is_rooted(agent):
            return -1  # rooted: no walking into range
        profile = attack_profile_for_agent(session, agent)
        if name == sheet.UNARMED_ACTION and equip.get_equipped_weapon(session, agent):
            return sheet.UNARMED_RANGE
        if profile.get("action") == name or (
            name == sheet.UNARMED_ACTION and profile.get("item_id") is None
        ):
            return int(profile.get("range", 1))
        return int(profile.get("range", 1))

    def executor(session, agent, area, turn):
        return resolve_attack(
            session,
            agent,
            area,
            target_id=(turn.target or "").strip(),
            action_name=name,
        )

    # Always re-register: engine clear_turn_verbs_for_tests wipes the registry but
    # this module-level set survives across create_app() reloads in tests.
    ctx.register_turn_verb(
        name,
        executor,
        description=f"Combat attack action {name!r}",
        validate_turn=validate_turn,
        path_target_from_turn=path_target,
        path_range_from_turn=path_range,
    )


def register_known_attack_verbs(ctx, session=None) -> None:
    ensure_attack_verb(ctx, sheet.UNARMED_ACTION)
    if session is None:
        return
    inv = sys.modules.get("studio_plugin_rpg.inventory.state")
    if inv is None:
        return
    handlers = sys.modules.get("studio_plugin_rpg.combat.handlers")
    serialization = sys.modules.get("studio_plugin_rpg.inventory.serialization")
    ext = inv.ensure_inventory_state(session)
    for agent_id, items in (ext.get("by_agent") or {}).items():
        del agent_id
        if not isinstance(items, list):
            continue
        for item in items:
            combat = sheet.parse_item_combat(item)
            if combat and combat.get("slot") == sheet.WEAPON_SLOT:
                for verb in (
                    handlers.weapon_attack_verbs(item, combat)
                    if handlers is not None
                    else ([str(combat["action"])] if combat.get("action") else [])
                ):
                    ensure_attack_verb(ctx, verb)
            if handlers is None or serialization is None:
                continue
            actions = serialization.deserialize_actions(item.get("actions"))
            for name, action in actions.items():
                if getattr(action, "handler_id", None) == handlers.HANDLER_ID:
                    ensure_attack_verb(ctx, str(name))


def _can_fight(agent) -> bool:
    """Downed and dead characters stay out of the turn order."""
    return agent is not None and not sheet.is_dead(agent) and not sheet.is_downed(agent)


def _drop_out_of_action(session, order: list[str]) -> list[str]:
    """Remove downed/dead ids from an existing order (and save it when it changed)."""
    from backend.initiative import put_initiative

    kept = [aid for aid in order if _can_fight(session.get_agent(aid))]
    if kept != order and kept:
        put_initiative(session, enabled=True, order=kept, index=0)
    return kept


def roll_initiative_for_area(
    session, *, rng: random.Random | None = None, only: set[str] | None = None
) -> tuple[list[str], str]:
    """Roll d20 + DEX bonus for every agent in the active area who can fight.

    Returns ``(order, note)``: agent ids highest roll first, and a short
    "Goblin 17, Mira 12" line for the combat start message.
    """
    area = session.areas.get(session.active_area_id)
    agents = [
        a
        for a in (getattr(area, "agents", None) or [])
        if _can_fight(a) and (only is None or a.id in only)
    ]
    rolls = []
    for agent in agents:
        bonus = _stat_mod(_skills_sheet(agent).get("stats") or {}, "DEX")
        total = dice.roll_d20(rng=rng) + bonus
        rolls.append((total, bonus, agent))
    rolls.sort(key=lambda row: (row[0], row[1]), reverse=True)
    order = [agent.id for _, _, agent in rolls]
    note = ", ".join(f"{agent.name} {total}" for total, _, agent in rolls)
    return order, note


def _bystanders(session, fighters: set[str]) -> set[str]:
    """Everyone else in the area who could act: they watch, and get turns to talk."""
    area = session.areas.get(session.active_area_id)
    return {
        a.id
        for a in (getattr(area, "agents", None) or [])
        if a.id not in fighters and _can_fight(a)
    }


def start_combat(session, teams: dict[str, str] | None = None) -> dict[str, Any]:
    """Start a fight.

    *teams* maps agent id -> team name (from the Start combat form); a blank
    team makes that character a bystander (in the turn order to talk, on no
    side). Without *teams*, everyone in the turn order (or the area) fights on
    their remembered / default team, and anyone without one watches.
    """
    from backend.initiative import get_initiative_state, initiative_enabled, put_initiative

    if not state.plugin_enabled(session):
        return {"ok": False, "message": "RPG plugin is not enabled."}
    teams_mod = sys.modules["studio_plugin_rpg.combat.teams"]
    init = get_initiative_state(session)
    order = list(init.get("order") or [])
    rolled_note = ""
    have_order = initiative_enabled(session) and bool(order)
    chosen: dict[str, str] = {}
    if teams is not None:
        chosen = {aid: teams_mod.clean_team(t) for aid, t in teams.items()}
        joining = {
            aid for aid, team in chosen.items() if team and _can_fight(session.get_agent(aid))
        }
        for aid, team in chosen.items():
            left_out = session.get_agent(aid)
            if not team and left_out is not None and teams_mod.saved_team(left_out) != "none":
                sheet.write_combat_field(session, left_out, "team", "none")  # remember it
        if not joining:
            return {"ok": False, "message": "Give at least one character a team to fight."}
        present = joining | _bystanders(session, joining)
        if have_order:
            order = [aid for aid in order if aid in present]
            missing = present - set(order)
            if missing:
                extra, rolled_note = roll_initiative_for_area(session, only=missing)
                order.extend(extra)
        else:
            order, rolled_note = roll_initiative_for_area(session, only=present)
        _, err = put_initiative(session, enabled=True, order=order, index=0)
        if err:
            return {"ok": False, "message": err}
    elif not have_order:
        # No turn order yet: everyone in the area with a team rolls (d20 + DEX).
        area = session.areas.get(session.active_area_id)
        with_team = {
            a.id for a in (getattr(area, "agents", None) or []) if teams_mod.default_team(a)
        }
        if not with_team:
            return {
                "ok": False,
                "message": "There is nobody in this area to fight. Add some agents first.",
            }
        order, rolled_note = roll_initiative_for_area(
            session, only=with_team | _bystanders(session, with_team)
        )
        if not order:
            return {
                "ok": False,
                "message": "There is nobody in this area to fight. Add some agents first.",
            }
        _, err = put_initiative(session, enabled=True, order=order, index=0)
        if err:
            return {"ok": False, "message": err}
    else:
        order = _drop_out_of_action(session, order)

    seeded = []
    fight: dict[str, str] = {}
    for agent_id in order:
        agent = session.get_agent(agent_id)
        if agent is None:
            continue
        before = sheet.get_hp_block(agent)
        sheet.ensure_default_hp(session, agent)
        if not before.get("initialized"):
            seeded.append(agent.name)
        team = chosen.get(agent_id) if teams is not None else teams_mod.default_team(agent)
        if not team:
            continue  # bystander: in the turn order, on no side
        fight[agent_id] = team
        if teams_mod.saved_team(agent) != team:
            sheet.write_combat_field(session, agent, "team", team)  # suggest it next time
    teams_mod.set_fight_teams(session, fight)
    lethal = sys.modules.get("studio_plugin_rpg.combat.lethal")
    if lethal is not None:
        lethal.clear(session)  # an old fight's unanswered "finish them off?" is moot

    state.set_combat_active(session, True)
    if _ATTACK_CTX is not None:
        register_known_attack_verbs(_ATTACK_CTX, session)

    names = ", ".join(
        session.get_agent(aid).name if session.get_agent(aid) else aid for aid in order
    )
    seed_note = f" Seeded HP {state.DEFAULT_HP} for: {', '.join(seeded)}." if seeded else ""
    roll_note = f" (initiative rolls: {rolled_note})" if rolled_note else ""
    team_note = f" Teams: {teams_mod.summary(session)}."
    watching = [
        session.get_agent(aid).name
        for aid in order
        if session.get_agent(aid) is not None and aid not in fight
    ]
    if watching:
        team_note += f" Not fighting (can only talk): {', '.join(watching)}."
    text = f"[Combat Start] Combat begins! Initiative: {names}{roll_note}.{team_note}{seed_note}"
    emit = session.emit_area_event(text.strip())
    if not emit.ok:
        return {"ok": False, "message": emit.message}
    return {"ok": True, "message": emit.message}


def _clear_executions(session) -> None:
    """Fight-only state that ends with the fight: executions, teams, truces."""
    execution = sys.modules.get("studio_plugin_rpg.combat.execution")
    if execution is not None:
        execution.clear_all(session)
    teams_mod = sys.modules.get("studio_plugin_rpg.combat.teams")
    if teams_mod is not None:
        teams_mod.clear(session)
    surrender = sys.modules.get("studio_plugin_rpg.combat.surrender")
    if surrender is not None:
        surrender.clear_all(session)


def end_combat(session) -> dict[str, Any]:
    if not state.plugin_enabled(session):
        return {"ok": False, "message": "RPG plugin is not enabled."}
    if not state.combat_active(session):
        return {"ok": False, "message": "There is no fight going on."}
    from backend.initiative import initiative_enabled, put_initiative

    state.set_combat_active(session, False)
    _clear_executions(session)
    # The turn order belonged to the fight. Leaving it on would keep anyone who
    # surrendered (or sat out) from ever acting again, and the next fight would
    # reuse this order instead of rolling fresh.
    if initiative_enabled(session):
        put_initiative(session, enabled=False)
    emit = session.emit_area_event("[Combat End] Combat is over.")
    if not emit.ok:
        return {"ok": False, "message": emit.message}
    return {"ok": True, "message": emit.message}


def handle_area_event(session, **payload) -> None:
    if not state.plugin_enabled(session):
        return
    text = str(payload.get("text") or "").strip()
    upper = text.upper()
    if upper.startswith("[COMBAT START]"):
        # Avoid re-entrant emit loops: start_combat emits again.
        # Only toggle when inactive and skip if this event already came from start_combat.
        if state.combat_active(session):
            return
        # Strip tag and treat as start request without double-emitting the same text.
        _start_combat_quiet(session)
    elif upper.startswith("[COMBAT END]"):
        if not state.combat_active(session):
            return
        state.set_combat_active(session, False)
        _clear_executions(session)


def _start_combat_quiet(session) -> dict[str, Any]:
    """Start combat without emitting another area event (listener path)."""
    from backend.initiative import get_initiative_state, initiative_enabled

    if not initiative_enabled(session):
        return {
            "ok": False,
            "message": "Enable initiative with a non-empty order before starting combat.",
        }
    order = list(get_initiative_state(session).get("order") or [])
    if not order:
        return {"ok": False, "message": "Initiative order is empty."}
    order = _drop_out_of_action(session, order)
    teams_mod = sys.modules["studio_plugin_rpg.combat.teams"]
    fight = {}
    for agent_id in order:
        agent = session.get_agent(agent_id)
        if agent is not None:
            sheet.ensure_default_hp(session, agent)
            fight[agent_id] = teams_mod.default_team(agent)
    teams_mod.set_fight_teams(session, fight)
    state.set_combat_active(session, True)
    if _ATTACK_CTX is not None:
        register_known_attack_verbs(_ATTACK_CTX, session)
    return {"ok": True, "message": "Combat started."}


def _apply_damage_and_maybe_down(
    session,
    attacker,
    target,
    damage_total: int,
) -> tuple[int, bool, bool]:
    """Apply damage. Returns (new_hp, out_of_fight, killed); Frail targets die at 0."""
    sheet.ensure_default_hp(session, target)
    block = sheet.get_hp_block(target)
    hp = int(block.get("hp") or 0)
    max_hp = int(block.get("max_hp") or state.DEFAULT_HP)
    new_hp = max(0, hp - damage_total)
    sheet.write_hp(session, target, hp=new_hp, max_hp=max_hp)
    if new_hp > 0:
        return new_hp, False, False

    from backend.initiative import remove_agent

    already_down = hp <= 0
    killed = sheet.has_trait(target, "frail")
    if killed:
        sheet.write_dead(session, target, True)
    remove_agent(session, target.id)
    # Defer [Downed] area events until after the turn increments session_turn.
    # Emitting mid-verb uses the previous turn number and sorts before the attack.
    if not already_down:
        text = (
            f"[Death] {target.name} is killed by {attacker.name}."
            if killed
            else f"[Downed] {target.name} is downed by {attacker.name} and leaves the fight."
        )
        _deferred_downed_events.append((id(session), text, [target.id, attacker.id]))
    execution = sys.modules.get("studio_plugin_rpg.combat.execution")
    if execution is not None:
        execution.cancel_when_actor_drops(session, target)
    teams_mod = sys.modules.get("studio_plugin_rpg.combat.teams")
    if teams_mod is not None and not already_down:
        teams_mod.announce_new_leader(session, target, queue_area_event)
        note = teams_mod.side_down_note(session, target)
        if note:
            queue_area_event(session, note)
    return new_hp, True, killed


def queue_area_event(session, text: str) -> None:
    """Emit *text* to the area right after the current turn (keeps history order)."""
    _deferred_downed_events.append((id(session), text, None))


def queue_fact(session, text: str, about: list[str]) -> None:
    """Like ``queue_area_event``, but marked as an engine fact about *about* (agent ids)."""
    _deferred_downed_events.append((id(session), text, list(about)))


def flush_deferred_downed_events(session) -> None:
    """Emit queued downed narrator lines (call after a successful turn)."""
    global _deferred_downed_events
    if not _deferred_downed_events:
        return
    sid = id(session)
    remaining: list[tuple[int, str, list[str] | None]] = []
    for queued_sid, text, about in _deferred_downed_events:
        if queued_sid != sid:
            remaining.append((queued_sid, text, about))
            continue
        if about is None:
            session.emit_area_event(text)
        else:
            state.emit_fact(session, text, about=about)
    _deferred_downed_events = remaining


def _with_effect(outcome: ActionOutcome, note: str) -> ActionOutcome:
    if not note:
        return outcome
    return ActionOutcome(
        result=(outcome.result or "").rstrip() + note,
        passive_result=(outcome.passive_result or "").rstrip() + note,
    )


def resolve_attack(
    session,
    agent,
    area,
    *,
    target_id: str,
    action_name: str,
    rng: random.Random | None = None,
) -> ActionOutcome | str:
    gate = can_attack(session, agent.id)
    if gate:
        return gate

    target_id = (target_id or "").strip()
    target = area.get_agent_by_id(target_id) if area is not None else None
    if target is None and session is not None:
        target = session.get_agent(target_id)
    if target is None:
        return f"Agent {target_id!r} not found."
    if target.id == agent.id:
        return "You cannot attack yourself."

    agent_area = session.get_area_for_agent(agent) if session is not None else area
    target_area = session.get_area_for_agent(target) if session is not None else area
    if agent_area is None or target_area is None or agent_area is not target_area:
        return f"{target.name} is not in your area."

    target_gate = can_be_attacked(session, target) or truce_problem(session, agent, target)
    if target_gate:
        return target_gate

    profile = attack_profile_for_agent(session, agent)
    blocked = blocked_weapon_verbs(session, agent)
    if action_name in blocked:
        return blocked[action_name]
    if action_name == sheet.UNARMED_ACTION:
        if sheet.UNARMED_ACTION not in weapon_verbs_for_agent(session, agent):
            return "You have a weapon equipped; use its attack action instead of unarmed."
        profile = sheet.unarmed_profile()
    else:
        allowed = weapon_verbs_for_agent(session, agent)
        if action_name not in allowed:
            if not allowed:
                return (
                    "Equipped weapon has no attack actions. "
                    "Add Manage actions with handler combat_attack (e.g. swing, shoot)."
                )
            listed = ", ".join(repr(v) for v in allowed)
            return f"You cannot use '{action_name}' right now (equipped weapon attacks: {listed})."

    action_range = int(profile.get("range", 1))
    dist = chebyshev_distance(agent.position, target.position)
    if dist > action_range:
        return (
            f"Unfortunately you are too far from {target.name} to {action_name} "
            f"(range {action_range}, distance {dist})."
        )

    sheet.ensure_default_hp(session, agent)
    sheet.ensure_default_hp(session, target)

    attacker_sheet = _skills_sheet(agent)
    stats = attacker_sheet.get("stats") or {}
    attack_stat = str(profile.get("attack_stat") or "STR")
    mod = _stat_mod(stats, attack_stat)
    accuracy = int(profile.get("accuracy_bonus") or 0)
    skill_name, skill_bonus = weapon_skill_bonus(
        attacker_sheet.get("skills") or {}, list(profile.get("tags") or [])
    )
    d20 = dice.roll_d20(rng=rng)
    total = d20 + mod + accuracy + skill_bonus
    ac = equip.compute_ac(session, target)
    hit = total >= ac
    roll_detail = f"d20={d20}+{attack_stat}{mod:+d}"
    if accuracy:
        roll_detail += f"+weapon{accuracy:+d}"
    if skill_bonus:
        roll_detail += f"+{skill_name}{skill_bonus:+d}"
    roll_detail += f"={total} vs AC {ac}"

    weapon_name = profile.get("name") or action_name
    attack_bonus = mod + accuracy + skill_bonus
    handlers = sys.modules.get("studio_plugin_rpg.combat.handlers")

    combat_action = None
    if handlers is not None and action_name != sheet.UNARMED_ACTION:
        inv = sys.modules.get("studio_plugin_rpg.inventory.state")
        item = None
        item_id = profile.get("item_id")
        if inv is not None and item_id:
            items, index = inv.find_item(session, agent.id, str(item_id))
            if index is not None:
                item = items[index]
        combat_action = handlers.find_combat_attack_action(item, action_name)

    if not hit:
        if combat_action is not None and handlers is not None:
            return handlers.format_attack_outcome(
                action=combat_action,
                actor_name=agent.name,
                target_name=target.name,
                action_name=action_name,
                weapon_name=str(weapon_name),
                hit=False,
                attack_roll=d20,
                attack_bonus=attack_bonus,
                attack_total=total,
                target_ac=ac,
                attack_detail=roll_detail,
            )
        return ActionOutcome(
            result=f"You miss {target.name} with {action_name} ({roll_detail}).",
            passive_result=f"{agent.name} misses {target.name}.",
        )

    dmg = dice.roll_damage(str(profile.get("damage") or "1d4"), rng=rng)
    if isinstance(dmg, str):
        return dmg
    new_hp, downed, killed = _apply_damage_and_maybe_down(session, agent, target, int(dmg["total"]))
    effect_note = ""
    conditions = sys.modules.get("studio_plugin_rpg.conditions")
    if combat_action is not None and handlers is not None and conditions is not None and not downed:
        applied = []
        for name, turns in handlers.on_hit_conditions(combat_action):
            if conditions.apply_condition(session, target, name, turns) is None:
                applied.append(conditions.describe(name, turns))
        if applied:
            effect_note = f" {target.name} is {' and '.join(applied)}."
    if combat_action is not None and handlers is not None:
        return _with_effect(
            handlers.format_attack_outcome(
                action=combat_action,
                actor_name=agent.name,
                target_name=target.name,
                action_name=action_name,
                weapon_name=str(weapon_name),
                hit=True,
                attack_roll=d20,
                attack_bonus=attack_bonus,
                attack_total=total,
                target_ac=ac,
                attack_detail=roll_detail,
                damage_detail=str(dmg["detail"]),
                damage_total=int(dmg["total"]),
                target_hp=new_hp,
                downed=downed,
                killed=killed,
            ),
            effect_note,
        )
    if killed:
        down_note = f" {target.name} dies!"
    elif downed:
        down_note = f" {target.name} is downed!"
    else:
        down_note = f" ({target.name} HP {new_hp})."
    return ActionOutcome(
        result=(
            f"You hit {target.name} with {action_name} ({roll_detail}); "
            f"damage {dmg['detail']}.{down_note}"
        ),
        passive_result=(
            f"{agent.name} hits {target.name} with {weapon_name} "
            f"for {dmg['total']} damage."
            + (" They die!" if killed else " They fall!" if downed else "")
        ),
    )


def out_of_action_turn_override(session, agent):
    """Dead and downed characters lose their turn (no LLM call)."""
    if not state.plugin_enabled(session):
        return None, None
    from campaign_rpg_engine import AgentCompoundTurn

    if sheet.is_dead(agent):
        turn = AgentCompoundTurn(reasoning="Dead; no turn.", action="none")
        return turn, f"{agent.name} is dead."
    if sheet.is_downed(agent):
        turn = AgentCompoundTurn(reasoning="Downed; this turn is lost.", action="none")
        return turn, f"{agent.name} is downed and cannot act."
    return None, None
