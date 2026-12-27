"""Combat teams, ranks and leaders.

- Teams are picked when combat starts (Start combat form: one Team box per
  character; blank = a bystander who takes turns to talk but cannot attack or
  be attacked). More than two teams is fine.
- Each character remembers its last team (``combat_plugin.team``) so the next
  fight suggests it; characters without one get "party" (players) or "foes".
- Rank is a number the GM sets per character (``combat_plugin.rank``). The
  highest-ranked member of a team who can still act leads it (ties: earlier in
  the turn order). When a leader drops, the next one takes command.
- Truces (accepted surrenders) stop two teams from attacking each other.

Fight state lives in the combat extension::

    {"teams": {"<agent id>": "<team>"}, "truces": [["goblins", "party"]]}
"""

from __future__ import annotations

import sys
from typing import Any

state = sys.modules["studio_plugin_rpg.combat.state"]
sheet = sys.modules["studio_plugin_rpg.combat.sheet"]

PLAYER_DEFAULT = "party"
OTHER_DEFAULT = "foes"
STAYS_OUT = "none"  # saved team meaning "leave this character out of fights"


def clean_team(raw: Any) -> str:
    return " ".join(str(raw or "").strip().lower().split())


# --- per character ------------------------------------------------------------


def saved_team(agent) -> str:
    return clean_team(sheet.combat_block(agent).get("team"))


def default_team(agent) -> str:
    saved = saved_team(agent)
    if saved == STAYS_OUT:
        return ""
    return saved or (PLAYER_DEFAULT if agent.is_player else OTHER_DEFAULT)


def side_down_note(session, fallen) -> str | None:
    """'[Combat] Everyone on the party side is down.' when *fallen* was the last one up."""
    team = team_of(session, fallen.id)
    if not team:
        return None
    for aid in members(session, team):
        agent = session.get_agent(aid)
        if agent is not None and _can_lead(agent):
            return None
    return f"[Combat] Everyone on the {team} side is down."


def rank(agent) -> int:
    try:
        return int(sheet.combat_block(agent).get("rank") or 0)
    except (TypeError, ValueError):
        return 0


# --- fight state ----------------------------------------------------------------


def fight_teams(session) -> dict[str, str]:
    raw = state.ensure_combat_state(session).get("teams")
    return dict(raw) if isinstance(raw, dict) else {}


def set_fight_teams(session, teams: dict[str, str]) -> None:
    ext = state.ensure_combat_state(session)
    ext["teams"] = {aid: clean_team(t) for aid, t in teams.items() if clean_team(t)}
    ext["truces"] = []


def clear(session) -> None:
    ext = state.ensure_combat_state(session)
    ext["teams"] = {}
    ext["truces"] = []
    ext.pop("lethal_noted", None)


def team_of(session, agent_id: str) -> str:
    return fight_teams(session).get(agent_id, "")


def team_names(session) -> list[str]:
    out: list[str] = []
    for team in fight_teams(session).values():
        if team not in out:
            out.append(team)
    return out


def _turn_order(session) -> list[str]:
    from backend.initiative import get_initiative_state

    return list(get_initiative_state(session).get("order") or [])


def members(session, team: str) -> list[str]:
    """Agent ids on *team* in this fight (turn order first, then the rest)."""
    teams = fight_teams(session)
    ids = [aid for aid, t in teams.items() if t == team]
    order = _turn_order(session)
    return sorted(ids, key=lambda aid: (order.index(aid) if aid in order else len(order), aid))


def _can_lead(agent) -> bool:
    return agent is not None and not sheet.is_dead(agent) and not sheet.is_downed(agent)


def leader(session, team: str, *, also: str | None = None) -> str | None:
    """Highest-ranked member who can act (*also* counts even if down)."""
    best: tuple[int, int] | None = None
    best_id = None
    for pos, aid in enumerate(members(session, team)):
        agent = session.get_agent(aid)
        if agent is None or (aid != also and not _can_lead(agent)):
            continue
        key = (rank(agent), -pos)
        if best is None or key > best:
            best, best_id = key, aid
    return best_id


def is_leader(session, agent_id: str) -> bool:
    team = team_of(session, agent_id)
    return bool(team) and leader(session, team) == agent_id


# --- truces -------------------------------------------------------------------


def truces(session) -> list[tuple[str, str]]:
    raw = state.ensure_combat_state(session).get("truces") or []
    out = []
    for pair in raw:
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            out.append((str(pair[0]), str(pair[1])))
    return out


def add_truce(session, a: str, b: str) -> None:
    ext = state.ensure_combat_state(session)
    pairs = [list(p) for p in truces(session)]
    pair = sorted([a, b])
    if pair not in pairs:
        pairs.append(pair)
    ext["truces"] = pairs


def at_peace(session, team_a: str, team_b: str) -> bool:
    return tuple(sorted([team_a, team_b])) in {tuple(sorted(p)) for p in truces(session)}


def fight_over(session) -> bool:
    """No two hostile sides both still have someone standing."""
    names = team_names(session)
    if len(names) < 2:
        return False  # a fight without sides: the GM ends it
    standing = [
        t for t in names if any(_can_lead(session.get_agent(aid)) for aid in members(session, t))
    ]
    return not any(not at_peace(session, a, b) for a in standing for b in standing if a < b)


def are_enemies(session, a_id: str, b_id: str) -> bool:
    """True unless both are on teams that are the same or have a truce."""
    a, b = team_of(session, a_id), team_of(session, b_id)
    if not a or not b:
        return True  # fights started without teams: everyone may fight everyone
    return a != b and not at_peace(session, a, b)


def relation(session, viewer_id: str, other_id: str) -> str:
    """'ally', 'enemy', 'truce' or '' (no teams) as seen by *viewer_id*."""
    a, b = team_of(session, viewer_id), team_of(session, other_id)
    if not a or not b:
        return ""
    if a == b:
        return "ally"
    return "truce" if at_peace(session, a, b) else "enemy"


def summary(session) -> str:
    """'party: Bran (leader); goblins: Goblin (leader), Goblin 2' for messages."""
    parts = []
    for team in team_names(session):
        lead = leader(session, team)
        names = []
        for aid in members(session, team):
            agent = session.get_agent(aid)
            if agent is None:
                continue
            names.append(f"{agent.name} (leader)" if aid == lead else agent.name)
        parts.append(f"{team}: {', '.join(names)}")
    return "; ".join(parts)


def announce_new_leader(session, fallen, queue) -> None:
    """*fallen* just dropped: if they led their team, say who takes command."""
    team = team_of(session, fallen.id)
    if not team or leader(session, team, also=fallen.id) != fallen.id:
        return
    new_id = leader(session, team)
    new = session.get_agent(new_id) if new_id else None
    if new is not None:
        queue(session, f"[Command] {new.name} takes command of the {team}.")
