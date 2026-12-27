"""Combat prompt slot text."""

from __future__ import annotations

import sys

state = sys.modules["studio_plugin_rpg.combat.state"]
sheet = sys.modules["studio_plugin_rpg.combat.sheet"]
equip = sys.modules["studio_plugin_rpg.combat.equip"]
attack = sys.modules["studio_plugin_rpg.combat.attack"]


def _out_of_action_lines(session, agent) -> list[str]:
    """Characters in the same area who are downed or dead (they look normal otherwise)."""
    area = session.get_area_for_agent(agent)
    rows: list[str] = []
    for other in list(area.agents) if area is not None else []:
        if other.id == agent.id:
            continue
        if sheet.is_dead(other):
            rows.append(f"- {other.name} ({other.id}) is dead.")
        elif sheet.is_downed(other):
            line = f"- {other.name} ({other.id}) is downed (0 HP, cannot act)."
            execution = sys.modules.get("studio_plugin_rpg.combat.execution")
            for eid in execution.executions_on(session, other.id) if execution else []:
                if eid == agent.id:
                    line += (
                        " You are about to execute them: it happens at the start of "
                        "your next turn if you stay within 5 ft."
                    )
                else:
                    who = session.get_agent(eid)
                    name = who.name if who else eid
                    line += (
                        f" {name} is about to execute them: it happens at the start of "
                        f"{name}'s next turn unless they are healed, or {name} is downed, "
                        "stunned or moved more than 5 ft away (wounding alone does not stop it)."
                    )
            rows.append(line)
    if not rows:
        return []
    return ["", "Out of the fight nearby (cannot be attacked):", *rows]


def format_combat_prompt(session, agent) -> str:
    if not state.plugin_enabled(session):
        return ""

    equip.clear_stale_equipment(session, agent.id)
    block = sheet.get_hp_block(agent)
    if state.combat_active(session):
        sheet.ensure_default_hp(session, agent)
        block = sheet.get_hp_block(agent)

    hp = block.get("hp")
    max_hp = block.get("max_hp")
    if hp is None:
        hp_line = f"HP: (not set; defaults to {state.DEFAULT_HP} when combat starts)"
    else:
        max_part = f"/{max_hp}" if max_hp is not None else ""
        hp_line = f"HP: {hp}{max_part}"

    ac = equip.compute_ac(session, agent)
    conditions = sys.modules.get("studio_plugin_rpg.conditions")
    rooted = bool(conditions and conditions.is_rooted(agent))
    lines = [
        "Combat:",
        f"- {hp_line}",
        f"- AC: {ac}",
    ]
    traits = sheet.get_traits(agent)
    if traits:
        described = [f"{t} ({sheet.TRAIT_HELP[t]})" if t in sheet.TRAIT_HELP else t for t in traits]
        lines.append(f"- Your traits: {', '.join(described)}")
    if conditions is not None:
        lines.extend(conditions.condition_prompt_lines(session, agent))
    healing = sys.modules.get("studio_plugin_rpg.combat.healing")
    if healing is not None:
        lines.extend(healing.prompt_lines(session, agent))
    spells = sys.modules.get("studio_plugin_rpg.combat.spells")
    if spells is not None:
        lines.extend(spells.prompt_lines(session, agent))

    weapon = equip.get_equipped_weapon(session, agent)
    armor = equip.get_equipped_armor(session, agent)
    if weapon:
        item_id = weapon.get("item_id")
        verbs: list[str] = []
        handlers = sys.modules.get("studio_plugin_rpg.combat.handlers")
        if handlers is not None:
            verbs = attack.weapon_verbs_for_agent(session, agent)
        elif weapon.get("action"):
            verbs = [str(weapon["action"])]
        verb_part = f" [{', '.join(verbs)}]" if verbs else " (add combat_attack Manage actions)"
        lines.append(f"- Equipped weapon: {weapon.get('name')} ({item_id}){verb_part}")
    else:
        lines.append("- Equipped weapon: (none)")
    if armor:
        lines.append(f"- Equipped armor: {armor.get('name')} ({armor.get('item_id')})")
    else:
        lines.append("- Equipped armor: (none)")

    lines.extend(_out_of_action_lines(session, agent))
    loot = sys.modules.get("studio_plugin_rpg.combat.loot")
    if loot is not None:
        lines.extend(loot.prompt_lines(session, agent))
    lines.extend(
        [
            "",
            'Equip anytime: "action": "verb", "verb": "equip", "target": "<item_id>".',
            'Unequip: "verb": "unequip", "target": "<item_id>" or "weapon" / "armor".',
        ]
    )

    if not state.combat_active(session):
        lines.extend(
            [
                "",
                "You are currently not in combat.",
                "The game master starts combat; attack verbs (weapon actions or unarmed) work from then on.",
                (
                    "Until then you can talk, emote, use objects within reach, and equip or unequip gear."
                    if rooted
                    else "Until then you can move, talk, emote, use objects, and equip or unequip gear."
                ),
            ]
        )
        return "\n".join(lines)

    from backend.initiative import get_initiative_state

    init = get_initiative_state(session)
    order = list(init.get("order") or [])
    current_id = None
    try:
        idx = int(init.get("index") or 0)
        if 0 <= idx < len(order):
            current_id = order[idx]
    except (TypeError, ValueError):
        current_id = None

    teams = sys.modules.get("studio_plugin_rpg.combat.teams")
    my_team = teams.team_of(session, agent.id) if teams is not None else ""
    if my_team:
        lead = teams.leader(session, my_team)
        lead_agent = session.get_agent(lead) if lead else None
        if lead == agent.id:
            lead_text = "you lead it"
        else:
            lead_text = f"led by {lead_agent.name}" if lead_agent else "no leader standing"
        lines.extend(["", f"Your team: {my_team} ({lead_text})."])
        others = [t for t in teams.team_names(session) if t != my_team]
        peace = [t for t in others if teams.at_peace(session, my_team, t)]
        if peace:
            lines.append(
                f"Truce (surrender accepted) with: {', '.join(peace)}; you do not fight them."
            )
    lines.extend(["", "Combatants (initiative order — only these agents may be attacked):"])
    if not order:
        lines.append("- (none)")
    else:
        for aid in order:
            other = session.get_agent(aid)
            if other is None:
                lines.append(f"- {aid} (missing)")
                continue
            if attack.is_bystander(session, aid):
                continue  # takes turns to talk, but is not a combatant
            other_block = sheet.get_hp_block(other)
            ohp = other_block.get("hp")
            omax = other_block.get("max_hp")
            if ohp is None:
                hp_part = "HP ?"
            else:
                hp_part = f"HP {ohp}" + (f"/{omax}" if omax is not None else "")
            tags: list[str] = []
            if other.id == agent.id:
                tags.append("you")
            elif teams is not None:
                rel = teams.relation(session, agent.id, other.id)
                if rel:
                    tags.append(rel)
            if teams is not None and teams.is_leader(session, other.id):
                tags.append(f"{teams.team_of(session, other.id)} leader")
            if other.id == current_id:
                tags.append("current turn")
            if conditions is not None:
                tags.extend(conditions.status_tags(other))
            if other.id != agent.id:
                tags.extend(sheet.get_traits(other))
            tag_part = f" [{', '.join(tags)}]" if tags else ""
            lines.append(f"- {other.name} ({other.id}) {hp_part}{tag_part}")

    if attack.is_bystander(session, agent.id):
        lines.extend(
            [
                "",
                "You are not part of this fight. Nobody can attack you and you cannot attack.",
                "On your turn you can talk, emote and look; you cannot move or use things "
                "until the fight is over.",
            ]
        )
        return "\n".join(lines)

    profile = attack.attack_profile_for_agent(session, agent)
    verbs = attack.weapon_verbs_for_agent(session, agent)
    if attack._ATTACK_CTX is not None:
        for verb in verbs:
            attack.ensure_attack_verb(attack._ATTACK_CTX, verb)

    lines.extend(
        [
            "",
            "Combat is active. Attack actions:",
        ]
    )
    if not verbs:
        lines.append(
            "- (none — add Manage actions with handler combat_attack on the equipped weapon)"
        )
    else:
        skill_name, skill_bonus = attack.weapon_skill_bonus(
            attack._skills_sheet(agent).get("skills") or {}, list(profile.get("tags") or [])
        )
        stats_bit = (
            f"range {profile.get('range')}, "
            f"{profile.get('attack_stat')} +{profile.get('accuracy_bonus', 0)} accuracy, "
            f"damage {profile.get('damage')}"
            + (f" ({profile.get('name')})" if profile.get("name") else "")
            + (f", +{skill_bonus} to hit from your {skill_name} skill" if skill_bonus else "")
        )
        for verb in verbs:
            lines.append(f"- {verb}: {stats_bit}")
        example = verbs[0]
        example_target = next(
            (aid for aid in order if aid != agent.id and session.get_agent(aid) is not None),
            "agent_goblin",
        )
        lines.append(
            f'Example: "action": "verb", "verb": "{example}", '
            f'"target": "{example_target}" '
            "(path into range unless your move already reaches)."
        )
    execution = sys.modules.get("studio_plugin_rpg.combat.execution")
    if execution is not None and sheet.has_trait(agent, execution.TRAIT):
        lines.extend(
            [
                "",
                'Execute (Ruthless): "action": "verb", "verb": "execute", "target": "<downed agent id>" '
                "on a downed foe within 5 ft. It uses your action; the foe dies at the start of "
                "your next turn unless you move away, are stunned or downed, or they are healed.",
            ]
        )
        downed = [o for o in execution.downed_in_reach(session, agent)]
        if downed:
            lines.append(
                "- Downed within 5 ft now: " + ", ".join(f"{o.name} ({o.id})" for o in downed)
            )
    surrender = sys.modules.get("studio_plugin_rpg.combat.surrender")
    if surrender is not None and surrender.why_cannot_surrender(session, agent) is None:
        lines.extend(
            [
                "",
                'Surrender (you lead your team): "action": "verb", "verb": "surrender". It uses '
                "your action and gives up for your whole team; the other side's leader decides "
                "whether to accept. If they accept, your team leaves the fight and your fallen "
                "are spared.",
            ]
        )
    if surrender is not None:
        for team, other in surrender.pending(session):
            if teams is not None and team == teams.team_of(session, agent.id):
                lines.append(f"- Your team's surrender is waiting on the {other}.")
    return "\n".join(lines)
