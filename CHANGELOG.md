# Changelog — CampAIgn-RPG-Studio

Studio is distributed via GitHub only (not PyPI). Version tags match `pyproject.toml`.

---

## Unreleased

- **Memory editor for Chronicle characters.** The Edit agent window has a **Memory** section (the memory module, with an **Edit memory…** button), and the agent's right-click menu has **Memory…**. The window has three tabs: **Memories** (every memory in order, with its time, place and who was there, importance, how often lookups found it, and whether it's on the desk; search, **Edit**, **Remove**, **+ Add memory**), **Cards** (what the character thinks of each person and place; add, edit, remove), and **What <name> sees** (the memory part of the prompt exactly as the AI gets it now). Memories you add take a free-text time ("Before the move, on Earth") and sit before everything from play; they're found by lookup unless you tick **Put it on the desk now**, and a low importance lets a short-lived note be forgotten. Starting memories are just memories added before play: save the scene, or the agent template with **Include memory**. Other memory modules say they have no editor. Prompt previews and the editor no longer count as the character remembering (forgetting's lookup count). Routes: `GET/POST /api/agents/{id}/memory` (`?desk=true` adds the desk), `PUT/DELETE /api/agents/{id}/memory/{uid}`, `PUT/DELETE /api/agents/{id}/memory-cards`. Needs CampAIgn-RPG-Engine with the Chronicle editor (next release).
- **Busy characters stay put instead of being stopped by acting** (engine change). The player busy bar has a **Stop it** button (the engine's `stop` verb) and no longer asks before a move or action. New reference handler **`stop_busy`** ends timed actions early, for whoever uses it or everyone in the area (a fire bell).
- **Group actions.** The object action editor has **People needed** and **Most people** (engine group actions: the first waits, others join, then the rounds count down for everyone; shown as "· 2+ people"). New RPG handlers: **`group_check`** adds everyone's d20 + stat against a difficulty (put it first in a `sequence`; a fail stops the rest, e.g. lift the tree → `untie_agent` frees whoever is pinned and removes it) and **`group_contest`** (everyone rolls, highest wins; darts). The GM busy line shows group waiting.
- **Auto (GM top bar).** Keeps playing the round on the server: every character who hasn't acted yet (initiative order when on), then the next round. It waits on a player character who isn't busy and carries on after their turn; busy players get an automatic "keep at it" turn; asleep or inactive characters are skipped. **Stop** (GM button, or the Stop in the player client's Auto strip) turns it off at once; it also turns itself off after two failed turns in a row, 200 turns in one go, or when nobody can act. While it plays, other turn requests are refused. Routes: `GET /api/auto`, `POST /api/auto/start`, `POST /api/auto/stop`, `POST /api/player/auto/stop`; `auto` is in the snapshot and player view. Code: `backend/auto_run.py`.
- **Actions that take time, and sleep.** The object action editor has **Rounds it takes** (1 = right away; more keeps the character busy until done; shown as "· 3 rounds"). The GM turn panel and the player client show what a character is busy with; the player is asked before a move or action that would stop it. New reference handler **`sleep`** (`sleep_rounds` or `until` HH:MM): the character sleeps (inactive) and wakes by itself; others get **Wake** in the player right-click menu (the engine's `wake` verb), and sleepers show as asleep. Player view adds `busy`, `asleep`, and `asleep` on agents.
- **Carried items and give/show accept names.** A verb target naming a carried item ("Glass of Red Wine") becomes its item id, and give/show take "<person> <item>" with names ("Holt Glass of Red Wine"); case is ignored and the first match wins. Uses the engine's new `register_target_resolver`; ids work as before.
- **Each player character keeps its own speech draft in the GM turn panel.** Say, To, tone and Everyone used to be shared, so one character's draft carried over to the next. Switching the active character now saves one draft and loads the other's; after a turn goes through, that character's Say and tone clear and its To stays (you usually keep talking to the same people).
- **Shout box is now Everyone.** The engine replaced `shout` with "everyone" in `to`. The GM turn panel's and player client's Shout box is now **Everyone (the whole area hears)** and sends a say with `"to": ["everyone"]`; hearers read "Juno says to everyone: ...". Hints and messages say Everyone instead of Shout.
- **Used-up items say so.** When a carried item's action uses it up (`inventory_consume`, a sequence, a use-up), the result ends with "(Mug of Beer is used up.)". In a tavern test a drink's taste line alone read like a sip, so the character went to drink again with nothing left and lost the turn.
- **Emote "Everyone sees" box.** Emotes are now seen only by their target and the people in conversation with the character (engine change). An **Everyone sees** box next to the player client's emote field, and in the GM turn panel when the action is emote, sends `"target": "everyone"` so the whole area sees it. The player client's hint says so.
- **AI reasoning field switch.** Session panel, under Prompt coordinates: **AI reasoning field** On / Off. Off leaves the `"reasoning"` key (the character's private thoughts) out of AI replies, for fewer tokens; it's saved with the game. New `PUT /api/reasoning-field` (`{"enabled": bool}`). This is separate from Settings → Reasoning (the provider's hidden thinking).
- **Vision follows the coordinate mode.** The player client's Vision panel and the GM's Passive vision panel now show the same text the character's prompt does: in relative mode, directions and distances ("Pip, South-West of you, 10 ft away") instead of grid numbers. Uses the engine's new `Session.passive_vision_for`.
- **Say hint updated** under the player client's say box, to match attention: people in the conversation or listening also hear a say.
- **Puzzles: full coordinates recommended.** The Puzzles plugin's description (Plugins tab and `docs/handlers.md`) now recommends setting **Prompt coordinates** to **Full** for puzzle scenes: pushing blocks and standing on plates means planning exact tiles, which is easier with grid numbers than with "North of you, 10 ft".
- **Say, shout and listen.** Speech is no longer heard by the whole room. In `/play/generic`, under the say box: **To:** buttons for the people here (it starts on whoever you spoke to last turn), a **Shout** tick box (everyone here hears; it hides **To**), and a folded **Tone** row (up to two tone words, which everyone who hears the line sees). **Send** stays off while a say has nobody picked. Only the people you pick, and anyone listening, hear your words; others see "Hero is talking to Pip." Right-click someone who is talking and choose **Listen to …**: you hear their last line, and everything they say or hear until your next turn. The GM's manual turn form has the same choices (Shout, To, Tone and a **listen** action), and combat bystanders can listen too. AI turns with a say to nobody (or say plus shout) are asked once more with a short note at the bottom of the prompt. The player view has `speech` (people, last spoken to, who can be listened to, tone words). Needs CampAIgn-RPG-Engine with say/shout/listen (next release).
- **World clock.** The initiative bar shows the game time ("Day 2, 9:40 AM (morning)" or "Clock off"), and **Clock…** opens its settings: clock on/off, day, time, **minutes per round**, and **Skip ahead** by hours and minutes. Always a 24-hour day; a round ends when someone who already acted this round acts again, and each round moves the clock forward. With the clock on, characters see the time of their turn under **Current situation**, and players see it in the status line of `/play/generic`. Undo winds the clock back with the turn. New `GET`/`PUT /api/world-clock` and `POST /api/world-clock/skip`; the player view has `world_clock`. Needs CampAIgn-RPG-Engine with the world clock (next release; Chronicle ships Engine and Studio together).
- **Affinity 3 removed (kept as the git tag `affinity-3-prototype`).** It's gone from the Create agent memory list, and the **Memory…** window (which only worked for Affinity 3) and its `/api/agent-memory` routes are removed. Tags, fact events, inactive characters and the rest stay. The Affinity 3 entries below are history.
- **Tags on areas, objects and characters.** Create/Edit area, object and agent have a new **Tags** field (comma-separated, e.g. `table, window seat`). Affinity 3 memory will use them to keep track of visits (which table, which room); nothing reads them yet. Tags are only sent when set or changed, so Studio keeps working with Engine 2.0.2 as long as the field is left empty. `POST /api/create-area` and `/api/edit-area` take `tags`. Needs CampAIgn-RPG-Engine with tags (next release).
- **Puzzles plugin: live text map.** Put `[live map]` in a room's description and characters in that room see a small grid of it (one letter per thing and person, with a key) under **Current situation**, always up to date. Puzzle rooms are much easier for the AI to plan with a picture of the layout. The room's description keeps your text without the mark and never changes as things move, so the prompt cache above memory holds (in a puzzle run, cached turn input went from 34% to 42%; a map in the description had broken the cache on almost every turn). Hidden objects stay off the map; editing the description keeps working. With Engine 2.0.2 (no current-situation lines) the grid replaces the mark in the description instead.
- **Puzzles plugin.** Enable **Puzzles** on the Plugins tab to build puzzle rooms with ordinary objects and the action editor: blocks that can be pushed (`puzzle_push`, one tile straight away from the pusher), a reset lever (`puzzle_reset`: pushed blocks go back, and optionally everyone goes back to a start tile), floor plates (`puzzle_plate`: a door is open only while a person or a pushed block stands on a plate for it, with optional open/closed looks), and ice (`puzzle_ice`: slides whoever steps on it until something blocks them; needs the next engine release). Doors between rooms use the existing `move_area` handler. Plates and ice set their own trigger range (0) and stop-movement setting, so the editor's trigger defaults just work. Moving a character with **Edit** now also tells plugins (the `agent_edited` event), so dragging someone onto a plate opens its door.
- **Handler list.** `docs/handlers.md` lists every interaction handler (reference handlers and each plugin's) with its settings; `scripts/list_handlers.py` regenerates it.
- **Memory window for Affinity 3 characters.** Right-click an Affinity 3 character and choose **Memory…** to see what it remembers: the desk (the memory part of its prompt, as last built), its filed memories (with kind, importance, who they're about, and whether they're on the desk), the people it knows (note and feelings), and the latest notebook entries (filed or still waiting). The GM can **Add memory…**, **Edit** or **Remove** a memory, and write a person's note. Removed memories stay in the save but the character no longer remembers them. This is also where starting memories go: add a backstory before the game starts (dated to the current session turn), and save the character as a template with its memory to reuse it. New `GET /api/agent-memory` and `POST /api/agent-memory`. Needs CampAIgn-RPG-Engine with Affinity 3 (next release).
- **Affinity 3 in Create agent.** The memory dropdown offers **Affinity 3** (the new memory for important characters in long games) with three settings: **Desk size** (tokens of memory in the prompt, default 2,500), **File memories every N own turns** (default 10) and **Or sooner, after this many unfiled tokens** (default 1,500). Agent templates now keep a character's memory settings too. Needs CampAIgn-RPG-Engine with Affinity 3 (next release); with Engine 2.0.2 the option isn't listed.
- **GM events can be marked as facts.** **Emit event…** has a new checkbox, **This is a fact**, for narration that certainly happened ("The old bridge collapsed."). Characters' memory (Affinity 3) then treats it as true rather than as something someone claimed. `POST /api/event` takes `fact: true`; `/api/health` `engine_features` gains `event_facts`, and the box is hidden when the installed engine doesn't have it. Needs CampAIgn-RPG-Engine with event facts (next release).
- **New optional `.env` lines: embedding model and preferred OpenRouter provider.** `.env.example` now shows `OPENROUTER_EMBED_MODEL` (default `qwen/qwen3-embedding-8b`), `FEATHERLESS_EMBED_MODEL` and `LOCAL_EMBED_MODEL`, the model the new memory system (Affinity 3) will use to search memories, and `OPENROUTER_PROVIDER`, which names OpenRouter providers to try first (empty = OpenRouter chooses; other providers stay as fallbacks). Needs CampAIgn-RPG-Engine with these settings (next release).
- **Item taken, given or picked up, and doors opened, are remembered as facts.** Looting ("Fighter takes Healing potion from Foe"), giving an item and picking something up now mark the line that onlookers see as an engine fact, with the characters involved. No extra lines are added. Object actions have a new checkbox in the action editor, **Passive line is a fact**, for GM-made actions such as unlocking a cage door. `/api/health` now lists `engine_features` (`action_facts`, `inactive_agents`), and the fact checkbox and the inactive toggle are hidden when the installed engine doesn't have them. Needs CampAIgn-RPG-Engine with action facts (next release); with Engine 2.0.2 these are plain lines, as before.
- **Inactive (asleep) characters.** Right-click a character and choose **Make inactive (asleep)**. An inactive character takes no turns, so it costs no AI calls, and remembers nothing that happens. It still stands on the map (faded), others can still see it, and it shows "(inactive)" in agent lists. **Make active (wake up)** brings it back and catches it up on the area's recent events since it fell asleep. Initiative skips inactive characters, and putting the current one to sleep moves the turn on. New `POST /api/agent-inactive`. Needs CampAIgn-RPG-Engine with inactive characters (next release); with Engine 2.0.2 the toggle says the engine is too old.
- **Combat outcomes are sent as engine facts.** Downed, killed, executed, finished off or spared after the fight, a surrender offered, accepted or refused, and a side laying down its arms: these area events now carry the engine's fact mark and the ids of the characters involved, so memory can trust that they happened. Needs CampAIgn-RPG-Engine with the fact mark (next release); with Engine 2.0.2 they are sent as plain area events, as before.
- **No dice math in what characters see others do.** In combat, witnessed attack lines (passive and miss passive text) never show roll math: the dice placeholders are left blank there and any leftover "(d20=13+STR-1=12 vs AC 11)" is removed, so memory keeps "Goblin 3 hits Bran". The attacker's own result still shows the full roll.
- **Undo length setting.** Settings has a new Undo section to choose how many turns can be undone (default 20, up to 50, 0 turns undo off). Each step is a full copy of the game in memory, so fewer steps use less RAM in long games. Lowering it keeps the newest steps. For a permanent value, set `CAMPAIGN_STUDIO_UNDO_STEPS` in `.env`.

---

## 2.1.0

**Requires:** `campaign-rpg-engine>=2.0.2` from PyPI (no walking through walls at unlimited speed, no diagonal squeeze through a cage's corner, a clearer error when an AI tries to interact with a person).

**Purpose:** Combat that plays like a D&D fight: teams, surrender, downed and dead characters, healing, spells and area attacks, locks and keys, searching and looting. The manual has a new combat chapter and a caged-captive walkthrough.

### Combat

- **Teams and Rank.** Start combat has a Team box for each character. The highest-ranked character who can still act leads the team. A blank box makes a **bystander**: they can talk, emote and look during the fight, but cannot attack or be attacked, and area attacks skip them.
- **The fight ends by itself** when only one side is left standing, and the turn order turns off. End combat also turns it off.
- **Downed and dead.** A character at 0 HP is downed and skips turns; dead characters stay dead. Downed characters stay out of new fights until healed. Map tokens show status words: downed or dead, worn gear, conditions such as rooted or stunned, and during a fight the team, leader and traits.
- **Traits:** **Frail** (dies at 0 HP instead of going down), **Ruthless** (can prepare an execution on a downed enemy; it happens at the start of their next turn unless someone heals the victim, or stuns, downs or moves the executioner away), **Lethal** (when its side wins, decides whether to finish off the downed enemies).
- **Surrender.** Only a team leader can surrender, and the other team's leader answers. AI leaders answer in character; a player leader gets a question card. Questions waiting on player characters, and any an AI could not answer, appear on the GM's main screen.
- **Healing** (`combat_heal`): potions and healing spells on carried items, for yourself, one ally or an area, with an optional cost (MP, charges) and "use up". Healed characters rejoin the fight.
- **Spells and area attacks** (`combat_spell`): damage from a stat, area radius, whether it hits allies, saving throws for half damage, and optional root or stun on a hit.
- **Requires skill** on heal and spell actions, weapon attacks and the rope: a goblin who loots prayer beads cannot start healing.
- **Search and loot.** Worn equipment is visible to everyone; what someone carries is not. Search shows the carried items privately; Loot takes one (by name, or at random if you haven't searched). Downed, dead, tied or stunned characters can be searched and looted.
- **Undo** takes back plugin data a turn changed (inventory, equipped gear), including a turn that ended the fight.
- Heal and spell actions use the GM's own Result and Passive text.

### Actions and handlers

- **Sequence** runs up to 20 steps (an "+ Add step" button) and stops at the first step that fails. A short summary line shows what it does, with a warning when a check comes after a change.
- New handlers: **inventory_require** ("Must be carrying", for keys), **skill_require** (on any object action), **set_object_blocking** (open a door, raise a gate). **resource_adjust** can refuse when there isn't enough.
- Plugins can add a start-of-turn hook (`register_turn_start`) and status words on map tokens.

### Other

- Studio reads its own `.env` at startup, so the OpenRouter key and model set there are used without any other setup.
- Help text for Lethal and the "none" team matches how they work now.
- **User manual:** a combat chapter (teams and bystanders, surrender, downed and dead, Lethal, healing, spells, locks and keys, search and loot), a second handlers page, and the goblin-cave walkthrough now locks Mira in a cage with a key the jailer carries.

---

## 2.0.0

**Requires:** `campaign-rpg-engine>=2.0.1` (from PyPI)

**Purpose:** Studio for engine 2.0: settings for structured output, reasoning and the request time limit; the fixed system/user prompt; Affinity 2.0 for named NPCs; local model support; plugins that add their prompt text automatically; and a fix for 1.7.7 not starting.

### Upgrading from 1.7

| What changed | Before (1.7) | Now (2.0) | To get the old behavior |
|---|---|---|---|
| Studio starts | 1.7.7 crashed on start (`IndentationError` in `backend/app.py`) | Starts normally | — |
| Engine | `campaign-rpg-engine>=1.7.6` | `>=2.0.1` from PyPI | — |
| Prompt layout | Blocks could be reordered; plugin and lorebook slots added by hand | Fixed system/user order; enabled plugins and loaded lorebooks reach the prompt automatically | Old layouts still load (order ignored) |
| Plugin prompt sections | GM added `plugin_slot` blocks after enabling a plugin | Enabling a plugin adds them; disabling removes them | Remove a section in Prompt layout |
| Structured output | Plain JSON mode | **Automatic**: JSON mode for OpenRouter / Featherless, locked schema for local | Settings → Structured output, or `LLM_FORCE_JSON` |
| Hung AI requests | Could freeze a turn for 10+ minutes | Cancelled after 90 s (300 s local) with a clear error | `LLM_REQUEST_TIMEOUT=0` |
| Memory dropdown | All five modules | **Recent turns** and **Affinity 2.0**; the other three are hidden but still run for existing agents and saves | — |
| RPG stats | `CON STR DEX WIS INT CHM` | `STR DEX CON INT WIS CHA` | Old `CHM` values, actions and items are read as `CHA` |
| Start combat | Refused unless initiative was on with an order | Everyone in the area rolls d20 + DEX bonus when initiative is off | Set up initiative yourself first; an existing order is kept |

### Easier for new game masters

- **Game stats (plugins)** group on Create/Edit agent: six ability scores, a plain skills line (`stealth 3, persuasion 1`) and Max/Current HP. No more editing `private_data` JSON to make a DEX 14 goblin.
- **Starter weapons and armor** (`entity_templates/rpg-*.json`): Dagger, Club, Shortsword, Spear, Longsword, Greataxe, Shortbow, Light crossbow, Leather armor, Chain shirt, Chain mail, plus a Rope (tie up).
- **Gear** in the agent dialog's Game stats: pick a Weapon and Armor; saving gives and equips them. No trip to the Plugins tab to arm a goblin.
- **Token pictures can be uploaded**: the Token image box has an Upload picture button and a preview (no more copying files into Studio's folder and typing paths).
- **Sample art** for the goblin cave in `User Documents/Sample art/goblin-cave`: goblin, villager, campfire, tunnel, boulders, bones and a cave-floor pattern.
- **Copies of a character keep their gear**: saved agent templates carry inventory and what is equipped, each copy gets its own items, and copies are numbered (Goblin 2, Goblin 3).
- **Start combat** rolls initiative for the whole area when turn order is off.
- **AI setup banner** under the header while no key is configured, with a Set up AI button; the Settings "no key" line says where to get one.
- User manual chapter **Prepare your campaign**: build several maps in one session, save rooms and characters as templates, bring a prepared map in mid-game, when to use Load session versus Load…, and a step-by-step walkthrough that builds a goblin cave with three armed goblins and a captive to rescue; a Combat tutorial on weapon tags and weapon skills; adding art to the cave (token pictures, a floor and decorations) and what players see.
- Found while building that cave, and fixed: the header Area/Active dropdowns kept showing the old choice after creating an area; the map did not re-center on a new area; Descriptions were folded away in create dialogs; toasts showed text-console tips ("Use 'objects' or 'list'…", "memory=recent_turns"); the starting Explorer did not block movement, so a goblin could walk onto (and hide) them; the turn log said "Session 3" and doubled "[emote]"; a deleted character's carried items passed to the next character given the same id (a new Goblin 2 got two spears); a scene background only filled the space around the map (the grid stayed white on top; now it shows under the map and the outside is dimmed); human players could not untie a captive from the join client; in the join client, actions aimed at a character (Attack, Untie) sat in the Inventory list instead of that character's right-click menu; the map did not re-center when the Player turn panel opened, or in the join client after walking into another area.
- Plain-language help: hints under agent/object dialog fields, header tooltips, RPG panel text without JSON or handler jargon, handler dropdown descriptions with examples, and clearer interact/trigger choices.

### LLM settings

- **Structured output** dropdown (Automatic (default) / Off / JSON mode / Locked schema / Static schema), backed by the engine's `LLM_FORCE_JSON`.
- **Reasoning** dropdown (Provider default / Off / Low / Medium / High / Extra high), backed by `LLM_REASONING`; only sent to OpenRouter, and providers are never filtered.
- AI requests time out (engine `LLM_REQUEST_TIMEOUT`), showing a "did not answer within 90 seconds" turn error instead of freezing.
- **Local (Ollama / OpenAI-compatible)** provider: `LOCAL_LLM_BASE_URL`, `LOCAL_LLM_API_KEY`, `LOCAL_LLM_MODEL`.
- OpenRouter turns send an `x-session-id` header (from the engine) so a game keeps one provider and its prompt cache.
- README lists `LLM_FORCE_JSON`, `LLM_REQUEST_TIMEOUT` and `LLM_REASONING`.

### Prompt

- Prompt layout editor shows the fixed **System message** / **User message** groups; section text and slot settings stay editable. Prompt debug and preview show both messages.
- Loaded lorebooks are always in the prompt: always-on entries in the system message, keyword matches ("World info (relevant now)") in the user message.
- Enabling a plugin adds its prompt sections just before passive vision; disabling removes them; resetting the layout keeps them; loading a save adds any that are missing (pre-2.0 saves). Enable/disable responses report `prompt_slots_added` / `prompt_slots_removed`.

### Memory

- Create agent offers **Recent turns** (default; simple enemies) and **Affinity 2.0** (`affinity_2`, named NPCs) with its options; descriptions explain how each trims memory. Affinity 2.0's max summary length defaults to 2000.
- `GET /api/memory-modules` lists every module with `hidden: true/false`.

### RPG plugin

- Ability scores use D&D names and order (`STR DEX CON INT WIS CHA`); the old `CHM` is still read everywhere (sheets, `skill_check` stat, weapon/armor stats, item requirements).
- The abilities and skills prompt text is one line each instead of one line per stat.
- Plugin README explains how plugin text reaches the AI; combat panel and lorebook hints updated.
- A dropped item can always be picked up again (items granted from a template or the GM panel had no `pick_up` action once dropped).
- The inventory prompt's give example uses `agent_* obj_*` placeholders instead of made-up ids.
- Prompt rules say what to do instead of what not to do: "The game master starts combat; attack verbs work from then on. Until then you can move, talk, emote, use objects, and equip or unequip gear." (was "Do not use attack verbs until combat starts"; saying who starts combat stopped hostile characters trying attacks before it began: 2 attempts in 32 turns before, 0 after) and "Give and show always use "action": "verb" (interact is for objects in the room)." (was "Do not use action interact for give/show"). Checked live: no attacks before combat, no failed turns.
- **Conditions: Rooted and Stunned**, each for a number of the character's own turns (0 = until removed). Rooted characters cannot move or walk into range; stunned ones lose the turn without an AI call. Set them in the agent dialog, with a weapon's "On hit: root / stun", with the `apply_condition` handler on traps, or with a carried item's `apply_condition_to_target` action (rope → tie_up). Anyone next to a tied-up character can `untie` them (never themselves); everyone in the area is told who is tied up or stunned. Checked live: a tied-up captive stayed put and begged for help, the hero untied her, and a goblin raised the alarm.
- **Weapon tags and weapon skills**: weapons get a Tags field (starter weapons come tagged simple/martial, crude, blade, axe, ranged). A character with a skill named after a tag (`crude weapons 2`) adds it to attack rolls with that weapon, shown in the roll ("d20=13+STR-1+crude weapons+2=14 vs AC 10") and in the AI's attack list. Checked live: a goblin with `crude weapons 2` hit with its spear.
- Played live with DeepSeek V4.1 Flash on OpenRouter: a 14-turn standoff (the goblin surrendered and dropped his sword) and a 10-turn fight (hits, misses, HP and AC math correct; the downed goblin left initiative and combat ended), with no failed turns.

### Plugin API

- `ctx.register_turn_filter(fn)`: adjust a turn just before it runs; `ctx.register_turn_override(fn)`: replace a whole turn before the AI is asked; `ctx.register_after_turn(fn)`: run after a character's turn.
- `ctx.register_agent_template_data(export, apply)`: carry plugin data (such as inventory) inside saved agent templates.
- `register_entity_form_section(..., after_save=fn)` + `POST /api/entity-form-sections/after-save`: dialog sections can act after the entity is saved (for example giving items).

### Fixes

- 1.7.7 did not start (`IndentationError` in `backend/app.py`).
- Create-agent memory options are read per module, so options shared by several modules are no longer dropped.

### Housekeeping

- User manual (PDF) updated for 2.0.0: new pages for local models, Structured output, Reasoning and the fixed prompt layout; memory, lorebook and RPG chapters rewritten; 20 screenshots retaken. Linked from the top of the README.
- Requires engine 2.0.1, which brings the positive interact rule, emotes written about the character (no more "Hilda leveled my spear") and no failed turn for an empty `reasoning`.
- Studio installs the engine from PyPI again; uncomment `[tool.uv.sources]` in `pyproject.toml` to develop against a sibling engine checkout.
- `ruff check` / `ruff format` and Biome are clean, so CI passes.

### Development notes

Written in order during 2.0 development (newest first). Later entries replace earlier ones (for example the structured-output default went off → locked schema → Automatic, and Studio used the sibling engine checkout until the 2.0.0 PyPI release). The sections above describe the final state.


- Settings: **Structured output** has a new default, **Automatic (default)**, matching the engine's new `auto` mode: JSON mode for OpenRouter and Featherless, the locked schema for local servers (in DeepSeek tests on OpenRouter the locked schema caused cut-off replies and cost extra prompt tokens). **Locked schema (per-turn)** is still available. `GET /api/settings/llm` returns the setting as chosen (`auto` included) and `defaults.force_json` is `auto`; `PUT` accepts `auto`. Saving settings keeps Automatic, so switching provider later picks the right mode.
- AI requests now time out (engine `LLM_REQUEST_TIMEOUT`: 90 s, 300 s for local), so a hung provider shows a "did not answer within 90 seconds" turn error instead of freezing the game for 10+ minutes.
- Create agent: Affinity 2.0's max summary chars now defaults to 2000 (was 4000), from the engine.

- Create agent: memory module descriptions now say that **Recent turns** trims to about two thirds of the window at once when full, and that **Affinity 2.0** trims its detail in batches (engine prompt-caching changes; see the engine changelog). OpenRouter turns now also send an `x-session-id` header from the engine so a game stays on one provider and reuses its prompt cache.

- Create agent: the **Memory module** dropdown now offers only **Recent turns** (default; cheap, for simple enemies) and **Affinity 2.0** (named NPCs). **Salient turns**, **Rolling summary** and **Affinity** are hidden from the dropdown but still load and run for existing agents, saves and templates (Affinity 2.0 also builds on their code). `GET /api/memory-modules` still lists all modules and adds `hidden: true/false` to each.

- Settings: new **Reasoning** dropdown in the LLM settings, right below **Structured output** (Provider default / Off / Low / Medium / High / Extra high), backed by the engine's `LLM_REASONING` setting (engine 2.0 dev). Provider default sends nothing and keeps the model's own reasoning behavior; Off turns hidden thinking off on OpenRouter reasoning models such as DeepSeek V4 Flash, which otherwise thinks at high effort. Only sent to OpenRouter; providers are never filtered. `GET /api/settings/llm` returns `reasoning` (canonical mode) and `reasoning_modes`; `PUT` accepts `reasoning` (`none` counts as `off`) and rejects unknown values. In-memory for this session only, like the other LLM settings.

- Prompt layout editor: block order is fixed (engine 2.0 dev) and shown grouped as **System message** and **User message**. The move up/down buttons are gone; section text editing and slot settings work as before, and only plugin slots can be added (they go before passive vision) or removed. Old saved layouts with a custom order still load; the engine ignores the order and logs one line. Loaded lorebooks are now injected automatically (constant entries in the system message, keyword matches in the user message), so the Lorebooks tab no longer asks for a lorebook slot.
- Prompt debug view and full preview show both messages with **=== SYSTEM MESSAGE ===** / **=== USER MESSAGE ===** headings. `GET /api/prompt` and LLM turn results add `prompt_messages` (role/content list) and `prompt_display`; `prompt` is still the combined text. `/api/prompt-block-catalog` adds `fixed_layout` and `section_defaults` and only lists `plugin_slot` as an addable type.

- Settings: the **Structured output** dropdown now defaults to **Locked schema (per-turn, default)**, matching the engine's new default (`LLM_FORCE_JSON` unset or blank means `json_schema` instead of `off`). The option is preselected in the dropdown, the API's `defaults.force_json` is `json_schema`, and the frontend fallbacks use `json_schema`. Choosing **Off (plain JSON mode)** or **JSON mode** still switches to plain JSON mode. In-memory for this session only, like the other LLM settings.

- Studio now installs `campaign-rpg-engine` from the sibling local checkout `../CampAIgn-RPG-Engine` as an editable dependency (`[tool.uv.sources]` in `pyproject.toml`), so engine changes on the `2.0_beta_dev` branch are picked up without publishing to PyPI. This makes Studio depend on that sibling folder existing next to it. **Revert to the PyPI pin before a release** (re-comment the `[tool.uv.sources]` block and run `uv sync`).
- Settings and config understand the engine's new `local` LLM provider (2.0 dev, sibling engine checkout): the Settings provider dropdown has **Local (Ollama / OpenAI-compatible)**, the backend accepts `local` and stores its key/model in `LOCAL_LLM_API_KEY` / `LOCAL_LLM_MODEL`, and the local provider is reported as ready without an API key. `.env.example` and README list `LOCAL_LLM_BASE_URL`, `LOCAL_LLM_API_KEY` and `LOCAL_LLM_MODEL`.

- Settings: new **Structured output** dropdown in the LLM settings (Off (plain JSON mode) / JSON mode / Locked schema (per-turn) / Static schema), backed by the engine's provider-agnostic `LLM_FORCE_JSON` setting. `GET /api/settings/llm` returns `force_json` (canonical mode, also reading the older `LOCAL_LLM_FORCE_JSON` alias) and `force_json_modes`; `PUT` accepts `force_json` and rejects unknown values. In-memory for this session only, like the other LLM settings. Default off.

- The create-agent memory module dropdown lists the engine's new **Affinity 2.0** (`affinity_2`) module with its options: detail character budget (default 3000), summary interval, max summary chars (default 4000) and detail tail (default 2).

Fixes during development:


- Create-agent memory options are now read from per-module form fields. Modules that share a flag (`memory-summary-*` on Rolling summary / Affinity / Affinity 2.0, `memory-budget` on Salient turns / Affinity 2.0) produced duplicate form names, so the browser returned an empty value and the option was silently dropped.
- Hotfix for an `IndentationError` in `backend/app.py` introduced in 1.7.7 (the `--reload` block in `main()` lost its indentation), which stopped Studio from starting. No other changes.

---

## 1.7.7

**Requires:** `campaign-rpg-engine>=1.7.6`

### Plugins

- **Inventory**, **Skills**, and **Combat** are merged into one native plugin: **RPG** (`rpg`). One enable click turns on the full stack.
- Prompt layout slots stay named `inventory`, `skills`, and `combat` (owned by RPG).
- Handler ids and `private_data` keys (`skills_plugin`, `combat_plugin`) are unchanged.
- Session extension blobs remain `extensions.inventory` and `extensions.combat`.
- Loading a session that still lists `inventory` / `skills` / `combat` in `_studio_plugins.enabled` auto-migrates those ids to `rpg`.
- **Resources** under RPG: free-form named current/max pools in `private_data.resources_plugin` (mana, hunger, …).
- Handlers **`resource_adjust`** (amount +/−) and **`resource_require`** (gate if current &lt; cost) for object actions.
- Optional **thresholds** on each resource emit targeted or area events when a border is crossed (`below`/`above`, `value`/`percent`, `self`/`area`).
- Prompt slot `resources`; RPG panel **Set resource**; player view exposes `{ name, current, max }`.
- **Resource templates** library (`resource_templates/*.json`): save/apply named pools with thresholds from the Resources panel; agent entity templates already round-trip `private_data` (including resources).
- HP stays in `combat_plugin` (unchanged).

### Docs

- Plugins README and user manual Chapter 7 / Chapter 8 updated for the single RPG plugin (Inventory, Skills, Resources, Combat), resource templates/thresholds, and the play-client Resources panel.

---

## 1.7.6

**Requires:** `campaign-rpg-engine>=1.7.6`

### UI

- Modal backdrop dismiss only when the press **and** release both land on the backdrop (dragging text selection out of a form no longer closes the modal and loses edits).

- Settings modal scrolls within the viewport (no clipped overflow on short screens).
- Hosting settings UI keeps **Player seat lifetime** only (public base URL remains via `CAMPAIGN_STUDIO_PUBLIC_URL` / API for advanced hosting).
- App scrollbars use the dark theme palette.
- Settings dialog uses a wider two-column layout (LLM | Hosting); stacks on narrow viewports.

- Header toolbar vertically centers text actions with the taller icon buttons (settings / load / save).

### Hosting / player seats

- Settings → **Player seat lifetime (hours)** — default **3**; **0** means seats never expire (until Studio restarts). Applies to newly minted join links.

### Dev server

- Auto-reload is **opt-in** via `--reload` (off by default).
- On Ctrl+C, Studio wakes open SSE streams so they close before uvicorn’s graceful shutdown; avoids hang and ASGI CancelledError noise.

### Engine dependency

- Joint release with engine **1.7.6** (emote phrasing; session-scoped delete-agent; agent templates can preserve id for unique/affinity agents).

### Entity templates

- Save agent dialog: **Is this agent unique? (Save ID)** — when checked, the template keeps the agent id; load fails if that id already exists. Unchecked assigns a new id on load (previous default).

---

## 1.7.5

**Requires:** `campaign-rpg-engine>=1.7.4`

### Install

- Default engine install is **PyPI**; sibling editable `[tool.uv.sources]` is opt-in for co-development only (commented in `pyproject.toml`).

---

## 1.7.4

**Requires:** `campaign-rpg-engine>=1.7.4`

### Engine dependency

- Joint release with engine **1.7.4** (default prompt token budget regression update + LLM-failure unit test fix). No Studio feature delta vs **1.7.3** beyond hosting below.

### Remote hosting / player links

- `--host` / `--port` (and `CAMPAIGN_STUDIO_HOST` / `CAMPAIGN_STUDIO_PORT`) — default remains **`127.0.0.1:8765`**; use `--host 0.0.0.0` for a droplet/VPS.
- Optional **Public base URL** (`CAMPAIGN_STUDIO_PUBLIC_URL` or Settings → Hosting) so **Copy player join link** uses a reachable https host behind nginx.
- Settings section **Hosting / player links**; toast shows the copied join URL.
- README: **Remote host (droplet / VPS)** setup steps.

### Tests

- Inventory template-handler tests now create the library template in-test (no longer assume a pre-existing `ceramic-ball` file).

### Polish

- Header banner stays **Studio**-branded (shows engine version alongside).
- Default player-turn reasoning is **Looking around.** (was “Manual test turn.”).
- Play client cache-bust / subtitle wording for the join client.
- Dev dependency **`httpx2`** for Starlette `TestClient` (clears deprecation warning on pytest).

---

## 1.7.3

**Requires:** `campaign-rpg-engine>=1.7.3`

### Combat plugin

- New **Combat** plugin (`plugins/combat/`): HP/AC, equip/unequip weapons and armor, attack verbs while combat is active, unarmed (range 1, STR, 1d4).
- Start combat requires initiative on with a non-empty order; missing HP seeds to **10**. Downed (HP ≤ 0) removes the agent from initiative.
- GM panel **Start / End combat**; emit tags `[Combat Start]` / `[Combat End]` via the engine `area_event` hook.
- Prompt slot `combat` (place below inventory). Inventory shows `[equipped]` on equipped items; attack actions stay in the combat prompt.
- Object **Edit → Plugins**: set weapon/armor **stats** only (when Combat is enabled). Attack verbs + hit/miss text live under **Manage actions** (`combat_attack`); multiple verbs can share one weapon’s stats.
- Manage actions handler **`combat_attack`**: custom hit/miss templates with amber roll placeholders (`{attack_roll}`, `{damage_total}`, …).
- Combat panel: **Set max HP** for the active agent (fills current HP to max).

### Inventory GM setup

- Inventory panel: **Add object template to inventory** for the active agent (no dummy map object required).

### Plugin host

- `register_entity_form_section` + `GET /api/entity-form-sections` / `POST /api/entity-form-sections/merge` for plugin-driven create/edit form fields.

### Engine dependency

- Verb pathing honors explicit moves already in range; dynamic `path_range_from_turn` for weapon ranges.

---

## 1.7.2

**Requires:** `campaign-rpg-engine>=1.7.2`

### Featherless / concurrency UX

- Settings: **Concurrent LLM calls** checkbox — uncheck for one-at-a-time providers (sync memory consolidation; sequential affinity Call A/B).
- When the LLM provider returns a **concurrency limit** error, the GM gets a recovery modal: undo the last successful turn, optionally disable Concurrent LLM calls (recommended for Featherless).
- The modal also appears **as soon as background memory consolidation / affinity fails** with a concurrency limit (SSE `concurrency_limit`), not only on the next turn attempt.
- Play client shows a short toast pointing players at the GM when a seat turn hits the same limit.

### Fixes

- **Run turn ▶** re-enables correctly after a turn when initiative is off (was stuck greyed out).

---

## 1.7.1

**Requires:** `campaign-rpg-engine>=1.7.1`

### Initiative (turn order)

- Optional **initiative** mode: GM configures a session-wide turn order (manual add/reorder; no dice roll yet).
- Compact **initiative bar** under the map column when enabled: current actor, round, **Edit order…**, **Next ▶** (skip/advance without a turn).
- **Run turn ▶** stays manual — enabled only for the current **NPC** slot (never auto-LLM).
- Players may still **queue** compound-turn parts; **Send** is disabled until their slot (`can_act` + server 403 on `/api/player/turn`), with a clearer disabled Send state.
- Witnessed NPC compound turns group into one history card (same actor + session turn).
- Initiative state persists in session export/import (`extensions.initiative`).
- Header area actions compressed into a compact toolbar (`+` / Edit / Save… / Load… / Del).

---

## 1.7.0

**Requires:** `campaign-rpg-engine>=1.6.1`

### Player client (`/play/generic`)

- Playable player shell at `/play/generic/` with the same grid art (tokens, decorations) as the GM host.
- GM right-clicks a player agent → **Copy player join link** (short-lived seat token).
- Player API: `POST /api/seats`, `GET /api/player/view|me|assist`, `POST /api/player/turn` (Bearer seat or `?seat=`).
- View is filtered to the seated agent’s area (no hidden objects, no private LLM fields).
- Play by context menu: move / look / object interact / inventory verbs; **give** / **show** use an agent dropdown.
- Compound turns: right-click **queues** move/look/action chips under the map; **Say** / **Emote** / **Both** text dock; one **Send** commits the full turn (emote uses the action slot).
- Right-click a stacked tile opens a picker (all agents/objects on that cell), matching GM stack handling.
- Left **History** column lists each of the seated agent's compound turns as one block (step results joined), plus witnessed passive results, updated as the session advances.
- Live sync uses **Server-Sent Events** (`/api/session/stream`, `/api/player/stream`) instead of polling `/api/state` / `/api/player/view`.
- Seat token storage fails soft when the browser blocks `sessionStorage` (e.g. strict private windows).

---

## 1.6.1

**Requires:** `campaign-rpg-engine>=1.6.1`

### Prompt layout

- **Show preview** refreshes the assembled prompt and opens it in a centered modal (click outside, Close, or Escape to dismiss).
- Inline sidebar preview removed; fixed the old duplicate id that wrote prompt text into the Refresh button.

### Token budget UI

- Run turn button turns **red** when the estimate is over the hard max (yellow remains for the soft warning %).
- Context-menu **Run turn ▶** on an NPC uses the same green / yellow / red coloring (budget for that agent), including when you are currently playing as a player.
- Banner version reads `pyproject.toml` first so editable checkouts show **1.6.1** without a reinstall.

---

## 1.6.0

**Requires:** `campaign-rpg-engine>=1.6.0`

### Positioning

- Studio is the **GM host** (world/session authority), not a “reference app.” Player clients attaching later are planned, not implemented in 1.6.0.

### Hardening

- **Ruff** + GitHub Actions CI; **Biome** for `frontend/*.js`.
- FastAPI routes split into domain routers under `backend/api/`; thin `app.py`.
- Frontend: health/LLM settings carved to `frontend/api/settings.js`.
- `session_store` documented as single-session process singleton.

---

## 1.5.2

**Requires:** `campaign-rpg-engine>=1.5.2`

### Featherless + OpenRouter

- Settings gear: provider dropdown (OpenRouter | Featherless), API key, model.
- DeepSeek V4 Flash model ids differ: OpenRouter `deepseek/deepseek-v4-flash` vs Featherless `deepseek-ai/DeepSeek-V4-Flash` (documented in `.env.example`); switching provider in gear remaps that pair.
- In-memory only for this Studio process; permanent config via `.env` (see `.env.example`).

### Max input tokens

- Default hard cap **32768** estimated input tokens; turns refuse when over (engine `PromptTooLargeError`).
- Configurable **warning %** (default 90): Run turn button turns yellow at/above threshold, green below.
- Prompt API returns `over_warning` / `over_limit` / thresholds for the UI.

### Debug on failed turns

- Parse failures return `llm_response` / `prompt`; **Last response (debug)** and **Last prompt (debug)** update even when the turn fails.
- Engine repairs Featherless-style missing leading `{` on structured turns (see engine 1.5.2).

---

## 1.5.1

**Requires:** `campaign-rpg-engine>=1.5.1`

### Reference handlers — multi-step object actions

- `sequence` — run `handler_1`…`handler_3` in order (nested params use `1_` / `2_` / `3_` prefixes).
- `set_object_text` — update object `set_pdesc` / `set_desc` (`[none]` / `[empty]` to clear).
- `set_action_enabled` — show/hide an action on the current object (`target=_self` or name).
- `spawn_from_template` — spawn an entity-library object template near the actor (optional `dest-area` / `dest-at`).
- Object actions support `enabled` (Studio checkbox); disabled actions are hidden from vision and cannot be used.
- Action editor field type `template_id` — dropdown of entity templates (generic; used by spawn + inventory).

### Inventory — grant from template

- `inventory_add_from_template` — put a library object template into the actor's inventory (map-usable like pick_up; inventory plugin only).

### Turn undo

- Studio-only undo restores full session checkpoints (LLM and manual turns); Undo control in the UI.

### Prompt / vision UX (engine)

- `[far]` out-of-range object actions stay visible; `[emote]` third-person tagging; clearer unknown-interact failures with emote nudge.

---

## 1.5.0

**Requires:** `campaign-rpg-engine>=1.5.0`

### Affinity memory module

- Create-agent catalog includes built-in **`affinity`**: relationships (-10…+10) plus rolling summary (same summary interval/max/tail options as `rolling_summary`).
- Engine prompt block: Relationships → Summary → recent turns; parallel Call A/B consolidation.

### Removed: custom / uploaded memory modules

- Runtime registration (`register_memory_module_from_path` / `_from_source`), Studio upload UI, and fixture samples are **removed**.
- Memory modules are **built-in only**: ``recent_turns``, ``salient_turns``, ``rolling_summary``, ``affinity``.
- Saves referencing unknown ``module_id`` fail with a clear builtins-only error.

---

## 1.4.2

**Requires:** `campaign-rpg-engine>=1.4.2`

### Plugin fairness — schema-driven action editor + turn assist

- Handlers may declare `param_fields` + `summary_template` (engine registration / Studio `ctx.register_handler`). Catalog returns them on `GET /api/interaction-handlers`.
- Action editor and CLI builder render/emit generically from schema — **no** core `skill_check` / `move_area` / pass-fail branches in frontend.
- `register_player_turn_assist` + `GET /api/player-turn-assist`: plugins contribute `{id, label, verbs}` rows; player-turn panel filters verbs from assist (Inventory registers carried items). **Removed** `inventory_*` hardcoding from `playerTurnPanel.js`.

### Skills — pass/fail follow-up handlers

- Optional ``pass_handler`` / ``fail_handler`` on ``skill_check`` (plus ``pass_*`` / ``fail_*`` nested params), declared via `param_fields` / `handler_ref`.
- Uses engine ``run_named_handler`` after the roll; skills templates still own the spoken line (follow-ups are side effects).
- Example: DEX check → pass ``inventory_pick_up``, fail ``delete_self`` (trap).

### Action editor

- Viewport-capped modal with scrollable form and sticky Back/Save (from 1.4.1 polish).

---

## 1.4.1

**Requires:** `campaign-rpg-engine>=1.4.1`

### Skills plugin (`plugins/skills/`)

- Agent stats **CON / STR / DEX / WIS / INT / CHM** (1–20, default **10**) and named skills in `private_data` under `skills_plugin`.
- Handler **`skill_check`** — `handler_params`: `stat`, `dc`, optional `skill`, `fail_result`, `fail_passive`.
  - **Pass** → action's `result` / `passive_result`.
  - **Fail** → `ActionOutcome` from fail templates (engine 1.4.1).
- Prompt slot **`skills`** lists the active agent's stats and skills.
- Plugins panel: read-only sheet for the active agent; **Initialize stats in private_data** writes default all-10 JSON when missing. Edit values on the agent form afterward. Panel includes a JSON example (`skills`: name → level).
- Fix: editing **only** agent/object `private_data` in the Edit modal saves correctly (no longer blocked by “No changes applied” from the unrelated edit command).
- Fix: Plugins panel actions that return a snapshot (e.g. Initialize stats) refresh studio state so Edit agent shows updated `private_data` without a full page reload.

---

## 1.4.0

**Requires:** `campaign-rpg-engine>=1.4.0`

### Inventory plugin — give and show

- Turn verbs **`give`** and **`show`** — agent-to-agent carried-item actions (`target`: `"<agent_id> <item_id>"`, recipient first).
- **Range 1** (Chebyshev); auto-approach pathing toward the recipient (engine opt-in verb pathing).
- **`show`** — private detailed event to the recipient via `emit_area_event`; bystanders see passive `{actor} shows {item} to {recipient}` (recipient excluded from duplicate passive).
- Inventory prompt lists **`[give]`** **`[show]`** per carried item alongside **`[drop]`** and item actions.

### Repo hygiene

- `entity_templates/*.json` gitignored (library folder kept via `.gitkeep`).

---

## 1.3.1

**Requires:** `campaign-rpg-engine>=1.3.1`

### Area templates

- Save/load whole areas as reusable blueprints in `area_templates/` (`kind: "area"`).
- Includes grid bounds, decorations, and objects (optional toggle for hidden objects). Agents are not saved.
- REST: `POST/GET/DELETE /api/area-templates`, save-from-area, spawn (`mode: new|replace`), import/download.
- Header **Save area…** / **Load area…** buttons; Templates tab **Area templates** section.

### Assets

- Decoration uploads under `frontend/assets/` are gitignored (local only).

---

## 1.3.0

**Requires:** `campaign-rpg-engine>=1.3.0`

### Scene decorations

- Per-area **background** and **sprite** layers stored in engine snapshots (`decorations[]`, `snapshot_version` 5).
- Render stack: black viewport → background repeat → white grid → sprites by `z_index` → dashed grid lines → entity tokens.
- **Edit scene** toggle on Main tab — list panel, add/remove, move up/down, drag sprites, edit geometry.
- REST: `POST/PUT/DELETE /api/decorations`, `POST /api/decorations/reorder`.
- Decoration images under `frontend/assets/` (paths like `assets/floor.png`).

---

## 1.2.2

**Requires:** `campaign-rpg-engine>=1.2.1`

### Entity templates tab

- **Templates** tab — list, import, download, and remove library templates.
- `POST /api/entity-templates/import` — add a JSON file to the Studio library.

---

## 1.2.1

**Requires:** `campaign-rpg-engine>=1.2.1`

### Entity templates

- Save objects/agents as JSON templates under `entity_templates/` (no id or position).
- **Save as…** and **Load…** dialogs offer template library or file actions.
- Right-click empty tile → **Load…** (template library or file); right-click entity → **Save as…** (template library or file download)
- Agent save dialog: optional **Include memory** for recurring NPCs between sessions.
- API: `GET/POST/DELETE /api/entity-templates`, export/spawn-from-template, spawn at grid position with new ids.

---

## 1.2.0

**Requires:** `campaign-rpg-engine>=1.2.0`

### Plugin host

- Plugins tab — enable/disable per session, upload `.py` or `.zip` packages.
- `PluginContext` bridging handlers, turn verbs, prompt slots, events, and panel UI.
- Catalog APIs filter disabled plugin handlers, verbs, and prompt slots.

### Reference inventory plugin (`plugins/inventory/`)

- `inventory_pick_up` handler — carry objects off the map.
- `inventory_consume` handler — eat/drink carried items.
- Turn verbs: `drop` plus dynamic verbs per item action (`eat`, `drink`, …).
- Inventory prompt slot, Plugins panel (drop / use buttons).
- Grid interaction list hides `inventory_*` handlers (except pick up).

### Prompt layout

- `plugin_slot` block type in prompt editor and preview.

### Player turn panel

- Turn verb dropdown reloads when inventory changes; prefills target/verb for carried items.

---

## 1.1.1

Player turn panel on the left.

## 1.1.0

Player agents with manual compound turns; quick NPC runs.

## 1.0.1

Relative coordinate mode and agent blocking.
