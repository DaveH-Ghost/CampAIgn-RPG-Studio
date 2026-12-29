# CampAIgn-RPG-Studio plugins

Third-party plugins extend CampAIgn via a single `register(ctx)` entry point.

## Layout

```
plugins/
  my_plugin/
    __init__.py    # PLUGIN_ID, register(ctx)
```

Uploaded plugins are cached under `.custom_plugins/` (survives dev reload).

## Contract

```python
PLUGIN_ID = "my_plugin"
PLUGIN_LABEL = "My Plugin"
PLUGIN_VERSION = "1"
PLUGIN_DESCRIPTION = "Optional description"

def register(ctx):
    ctx.register_handler("my_handler", my_fn, description="...")
    ctx.register_turn_verb("use", my_verb_fn, description="...")
    ctx.register_prompt_slot("my_plugin", my_slot_renderer, description="...")
    ctx.register_player_turn_assist(my_assist_builder)
    ctx.on("turn_committed", my_listener)
    ctx.set_panel({
        "title": "My Plugin",
        "sections": [
            {"type": "text", "content": "Hello."},
            {"type": "button", "id": "ping", "label": "Ping"},
        ],
    })
    ctx.register_panel_action("ping", lambda session, params: {"ok": True, "message": "pong"})
```

Panel `sections` may also use **`collapse`**: `{ "type": "collapse", "id": "…", "title": "…", "collapsed": true, "sections": [ … ] }` (nested sections; open state is kept across panel refreshes). Button `inputs` support `text`, `number`, and `textarea`. Selects: `template_id` (entity templates) and `resource_template_id` (resource templates).

`register_handler` may also pass **`param_fields`** (list of field dicts) and **`summary_template`** (e.g. `"skill_check {stat} DC {dc}"`) so the Studio action editor renders params and manage-list summaries without frontend patches. Field `type` values: `text`, `textarea`, `number`, `select`, `area_id`, `template_id` (entity template library; optional `kind: "object"|"agent"` filter), `coord`, `handler_ref` (nested handler pick with `param_prefix` / `exclude_handlers`).

Extra field keys the editor understands:
- `addable: true` on a run of `handler_ref` fields (as in `sequence`): show the first one plus any filled ones, with an "+ Add step" button for the rest.
- Sequence step-order warning: a handler whose id ends in `_require` is treated as a check (it can refuse without changing anything). Mark a field `changes_when: "<value>"` if that setting also changes something (`inventory_require` use_up = yes), or `refuses_when: "<value>"` on a non-check handler if that setting lets it refuse (`resource_adjust` "refuse if not enough"). The dialog then warns when a step that can refuse comes after one that already changed something.

`register_player_turn_assist(builder)` — `builder(session)` returns `[{id, label, verbs: [str]}, ...]`. Host merges enabled plugins on `GET /api/player-turn-assist` for the player-turn verb/target UI.

`register_entity_form_section(kind, section_id, builder, private_key=..., apply_values=..., after_save=...)` — adds fields under create/edit **Plugins** (object or agent). Host merges via `GET /api/entity-form-sections` and `POST /api/entity-form-sections/merge`. Optional `after_save(session, entity, values)` runs after the dialog saved (`POST /api/entity-form-sections/after-save`) for changes outside `private_data`, such as giving items; it may return a toast note. A section can use `after_save` alone.

Turn hooks (only while the plugin is enabled):

- `register_turn_filter(fn)` — `fn(session, agent, turn)` returns `(turn, note)`; adjust a turn just before it runs (e.g. drop the move of a rooted agent).
- `register_turn_override(fn)` — `fn(session, agent)` returns `(turn, note)` to play that turn instead, without asking the AI (e.g. stunned), or `(None, None)`.
- `register_turn_start(fn)` — `fn(session, agent)` when that agent's turn starts, before overrides and before the prompt is built (the RPG plugin resolves prepared executions here). Undo of the turn also undoes what it changed.
- `register_player_questions(list_fn, answer_fn)` — ask a player something outside their turn. `list_fn(session, agent)` returns `[{"id", "text", "options": [{"id", "label"}]}]`; the join client shows each as a card with buttons and sends the choice to `POST /api/player/answer`, which calls `answer_fn(session, agent, question_id, option_id)` → `{"ok", "message"}`. The GM sees the same questions in a card on Studio's main screen ("Bran decides: …") and can answer for the player; add an optional `"gm_text"` worded for the GM ("Accept for the party…" rather than "You lead the party…"), otherwise `"text"` is shown. The RPG plugin uses it for "accept this surrender?" and Lethal's "finish them off?".
- `register_after_turn(fn)` — `fn(session, agent)` after that agent's turn (e.g. count down conditions).

`register_token_status(fn)` — `fn(session, agent)` returns status words such as `["downed"]`. They arrive as `status` on each agent in `/api/state` and the player view; both maps add a `status-<word>` class to the token and list the words in its tooltip (the RPG plugin uses `dead`, `downed`, `rooted`, `stunned`). Never sent to the AI.

`register_agent_template_data(export, apply)` — `export(session, agent)` returns a dict saved in `template["plugin_data"][plugin_id]`; `apply(session, new_agent, data)` restores it when the template is loaded (the RPG plugin carries inventory and equipped slots this way).

## How plugin text reaches the AI

Since 2.0 the prompt order is fixed: a system message that stays the same every turn (rules, output format, always-on lorebook entries, room, character) and a user message that changes every turn (keyword-triggered lorebook entries, memory, **plugin sections**, passive vision).

Each `register_prompt_slot` name becomes a plugin section. When the GM enables the plugin, Studio adds its sections to the prompt layout, just before passive vision; disabling removes them, resetting the layout keeps them, and loading a save puts back any that are missing. Nothing to arrange by hand. A renderer that returns an empty string adds nothing to the prompt.

Lorebooks need no setup either: loaded lorebooks are always in the prompt (always-on entries in the system message, keyword matches in the user message).

## Capabilities

| Method | Engine primitive |
|--------|------------------|
| `register_handler` | Interaction handler (+ optional `param_fields` / `summary_template` for Studio UI) |
| `register_turn_verb` | Compound `action: "verb"` |
| `register_prompt_slot` | Prompt text for each agent (added to the prompt automatically when the plugin is enabled) |
| `register_interact_template_vars` | Extra `{name}` entries in action-editor `?` help (when enabled); handlers must substitute them |
| `register_player_turn_assist` | Verb/target rows for Studio player-turn panel (when enabled) |
| `register_entity_form_section` | Create/edit modal Plugins fields → `private_data` merge, optional `after_save` |
| `register_turn_start` / `register_turn_filter` / `register_turn_override` / `register_after_turn` | Start, adjust, replace, or follow up a turn |
| `register_player_questions` | Yes/no style questions for players outside their turn |
| `register_token_status` | Status words on map tokens (GM and players) |
| `register_agent_template_data` | Plugin data inside saved agent templates |
| `on` | Session event listener (active when enabled) |
| `set_panel` / `register_panel_action` | Plugins tab UI |

## State

Store plugin data in `session.extensions[PLUGIN_ID]` (round-trips in saves).

Studio tracks enabled plugins in `session.extensions["_studio_plugins"]`.

## Examples

| Plugin | Path | What it shows |
|--------|------|----------------|
| **RPG** | `plugins/rpg/` | Inventory + Skills + Resources + Combat; slots `inventory` / `skills` / `resources` / `combat` |
| **Puzzles** | `plugins/puzzles/` | Push blocks (`puzzle_push`), reset lever (`puzzle_reset`), floor plates that hold a door open while pressed (`puzzle_plate`), sliding ice (`puzzle_ice`), and a live text map (put `[live map]` in a room description); doors between rooms use the reference `move_area` |
| Hello (tests only) | `tests/fixtures/plugins/hello_plugin/` | Minimal enable/disable, static panel, events |

### RPG setup (Inventory + Skills + Combat)

1. Enable **RPG** on the Plugins tab (one click).
2. That's it for the prompt: enabling RPG adds its `inventory`, `skills`, `resources` and `combat` sections to every agent's prompt (disabling removes them). Sections with nothing to show stay out of the prompt.

#### Inventory

1. On an object, add action `pick_up` with handler `inventory_pick_up` (range 1+).
2. Interact with `pick_up` to store the object off the map.
3. For consumables, add an interact action (e.g. `drink`) with handler `inventory_consume`.
4. Drop from the RPG panel or turn `action: "verb"`, `verb: "drop"`, `target: <item id>`.
5. Use carried items with `action: "verb"`, `verb: <action name>`, `target: <item id>` (e.g. `drink`).

Handlers whose id starts with `inventory_` (except `inventory_pick_up`) are **inventory-only** — hidden from map interaction lists and only usable while carried.

Carried items live in `session.extensions["inventory"]` and round-trip in session export/import.

#### Skills

1. Set stats and skills on **Create agent** / right-click → **Edit** → **Game stats (plugins)** → **Ability scores** (six numbers plus a skills line such as `stealth 3, persuasion 1`). The same section has **Hit points** (Max HP, Current HP). Under the hood this writes agent `private_data`:

```json
{
  "skills_plugin": {
    "stats": { "STR": 12, "DEX": 14, "CON": 10, "INT": 16, "WIS": 8, "CHA": 11 },
    "skills": { "lockpicking": 3 }
  }
}
```

Missing stats default to **10**. Modifier is `(score - 10) // 2`. The Plugins panel shows the active agent's sheet (read-only); **Give this agent a stat sheet (all 10s)** writes the defaults.

Skills format — string name to integer level:

```json
"skills": { "lockpicking": 3, "persuasion": 1 }
```

2. On an object action, set handler `skill_check` with params:
   - `stat` (required): `STR`/`DEX`/`CON`/`INT`/`WIS`/`CHA` (the pre-2.0 spelling `CHM` is still read as `CHA`)
   - `dc` (required): difficulty number
   - `skill` (optional): skill name; bonus = skill level if present
   - `fail_result` / `fail_passive` (optional): fail templates (`{actor}`, `{object}` ok)
   - `pass_handler` / `fail_handler` (optional): other handler ids to run after pass/fail
     (nested params as `pass_dest-area`, `fail_dest-at`, …). Cannot nest `skill_check`.
3. On a **pass**, the action's usual `result` / `passive_result` fire. On a **fail**, fail templates are used instead. Both support skills placeholders `{raw_roll}`, `{roll_bonus}`, `{modified_roll}`, `{dc_target}` (amber in the `?` help while RPG is enabled). Follow-up handlers run for side effects; skills keeps the narrative line.

#### Resources

1. On an agent, open the RPG panel (Resources section) and **Set resource** (name, current, max), or edit `private_data`:

```json
{
  "resources_plugin": {
    "mana": { "current": 5, "max": 10 },
    "hunger": {
      "current": 55,
      "max": 100,
      "thresholds": [
        {
          "id": "getting_hungry",
          "when": "below",
          "at": 50,
          "unit": "value",
          "text": "You are starting to get hungry.",
          "targets": "self"
        }
      ]
    }
  }
}
```

- `when`: `below` | `above` (fires once when crossing into that side)
- `unit`: `value` (absolute current) or `percent` (% of max)
- `targets`: `self` (only that agent) or `area` (broadcast in the agent’s area)

2. **Resource templates** (disk library `resource_templates/`):
   - **Save resource template** — name, max, default current, thresholds JSON array (`targets`: `self`|`area`).
   - **Apply template to active agent** — merges that pool (with thresholds) into the agent.
   - **Save active agent's resource as template** — copy an already-configured pool (including thresholds) into the library.
   - Agent **entity templates** already store `private_data`, so a spawned agent that was saved with resources does **not** need a resource template applied again.

3. Object actions:
   - `resource_adjust` — params `resource`, `amount` (+/−). Resource must already exist.
   - `resource_require` — params `resource`, `cost`; fails the action if `current < cost` (does not spend). Spend with a separate `resource_adjust` of −cost (or nest via another handler).

HP remains under `combat_plugin`; do not put HP in resources.

#### Combat

1. Put fighters in the **initiative** order, then **Start combat** (or emit `[Combat Start] …`). Start refuses if initiative is off/empty.
2. Create/edit an object → **Plugins → Combat**: set Weapon or Armor **stats** only (range, attack stat, damage, AC, …). Attack verb names are not set here.
3. **Manage actions**: add one or more actions (e.g. `swing`, `slash`, `shoot`) with handler **`combat_attack`**. Same weapon stats apply to all of them; hit text = action result/passive; miss text = `miss_result` / `miss_passive`. Amber placeholders: `{attack_roll}`, `{attack_bonus}`, `{attack_total}`, `{target_ac}`, `{attack_detail}`, `{damage_detail}`, `{damage_total}`, `{target_hp}`, `{target}`, `{action}`, `{weapon}`. The roll-math placeholders (`{attack_roll}`, `{attack_bonus}`, `{attack_total}`, `{target_ac}`, `{attack_detail}`, `{damage_detail}`) are left blank in passive text: witnesses see who hit whom, not the dice.
   **Weapon tags** (`"tags": ["simple", "crude"]` in `combat_plugin`) make weapon skills: an attacker with a skill named after a tag (`crude` or `crude weapons`) adds it to the attack roll. Only the best match counts. Unarmed attacks are tagged `unarmed`.
4. Grant gear: agent dialog → Game stats → **Gear** (weapon / armor dropdowns), or RPG panel → Inventory section → pick an object template → **Add to inventory**. Equip with verb `equip` / `unequip`.
5. Combat section → set active agent **max HP** (fills current HP). In combat, use a Manage-action attack name on the equipped weapon (or `unarmed`) with `target` = foe agent id.

HP defaults to **10** when combat starts if missing. HP ≤ 0 downs the agent (removed from initiative). No spectator turns in v1 — only agents on the initiative list act during combat.

Sessions that still list `inventory` / `skills` / `combat` as enabled migrate those ids to `rpg` on load.

## Docs

Engine primitives: [CampAIgn-RPG-Engine docs/guides/plugins.md](https://github.com/DaveH-Ghost/CampAIgn-RPG-Engine/blob/main/docs/guides/plugins.md).

New plugins should live here instead of ad-hoc `reference_handlers/` modules.
