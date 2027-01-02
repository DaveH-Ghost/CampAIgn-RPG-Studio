/**
 * Chronicle memory editor (Jan 2 2027).
 *
 * One window per character: every memory in time order, the people and place
 * cards, and the memory part of the prompt exactly as the AI sees it now. The
 * GM fixes, adds and removes memories here; starting memories are just memories
 * added before play (save the scene, or the agent template with "Include memory").
 * Opened from the Edit agent window and from the agent's right-click menu.
 */

import {
  addAgentMemory,
  editAgentMemory,
  getAgentMemory,
  putAgentMemoryCard,
  removeAgentMemory,
  removeAgentMemoryCard,
} from "./api.js";
import { bindBackdropDismiss } from "./modalDismiss.js";

const TABS = [
  { id: "memories", label: "Memories" },
  { id: "cards", label: "Cards" },
  { id: "desk", label: "What they see" },
];

let backdropEl;
let titleEl;
let bodyEl;
let errorEl;
let ready = false;

const PAGE = 50;

/**
 * @type {{ agentId: string, tab: string, search: string, order: string, limit: number,
 *   data: any, form: any }}
 */
const state = {
  agentId: "",
  tab: "memories",
  search: "",
  order: "newest",
  limit: PAGE,
  data: null,
  form: null,
};

function setup() {
  if (ready) return;
  backdropEl = document.getElementById("memory-editor-backdrop");
  titleEl = document.getElementById("memory-editor-title");
  bodyEl = document.getElementById("memory-editor-body");
  errorEl = document.getElementById("memory-editor-error");
  document.getElementById("memory-editor-close").addEventListener("click", close);
  bindBackdropDismiss(backdropEl, close);
  // Capture first so Escape closes only this window, not the Edit agent window under it.
  window.addEventListener(
    "keydown",
    (e) => {
      if (e.key !== "Escape" || backdropEl.classList.contains("hidden")) return;
      e.stopPropagation();
      if (state.form) {
        state.form = null;
        render();
      } else {
        close();
      }
    },
    true,
  );
  ready = true;
}

function close() {
  backdropEl.classList.add("hidden");
  state.data = null;
  state.form = null;
}

/** Open the editor for an agent (any memory module; others say they have none). */
export async function openMemoryEditor(agent) {
  setup();
  state.agentId = agent.id;
  state.tab = "memories";
  state.search = "";
  state.order = "newest";
  state.limit = PAGE;
  state.form = null;
  state.data = null;
  titleEl.textContent = `Memory — ${agent.name}`;
  errorEl.textContent = "";
  bodyEl.textContent = "Loading…";
  backdropEl.classList.remove("hidden");
  await apply(getAgentMemory(agent.id));
}

async function apply(request) {
  errorEl.textContent = "";
  let data;
  try {
    data = await request;
  } catch (err) {
    errorEl.textContent = String(err.message || err);
    return false;
  }
  if (!data?.ok) {
    errorEl.textContent = data?.message || "Something went wrong.";
    if (!state.data) bodyEl.textContent = "";
    return false;
  }
  state.data = data;
  render();
  return true;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function button(text, onClick, className) {
  const btn = el("button", className, text);
  btn.type = "button";
  btn.addEventListener("click", onClick);
  return btn;
}

function badge(text, title, kind = "") {
  const node = el("span", `memory-badge ${kind}`.trim(), text);
  if (title) node.title = title;
  return node;
}

function render() {
  const data = state.data;
  bodyEl.innerHTML = "";
  if (!data) return;
  if (!data.supported) {
    bodyEl.appendChild(el("p", "modal-hint", data.message));
    return;
  }

  const bar = el("div", "memory-tabs");
  for (const tab of TABS) {
    const label = tab.id === "desk" ? `What ${data.agent_name} sees` : tab.label;
    const btn = button(label, () => {
      state.tab = tab.id;
      state.form = null;
      render();
    });
    btn.classList.toggle("is-active", state.tab === tab.id);
    bar.appendChild(btn);
  }
  const count = data.memories.length;
  const limit = data.max_memories ? ` (limit ${data.max_memories})` : " (no limit)";
  const noun = count === 1 ? "memory" : "memories";
  bar.appendChild(el("span", "memory-count", `${count} ${noun}${limit}`));
  bodyEl.appendChild(bar);

  if (state.tab === "memories") renderMemories(data);
  else if (state.tab === "cards") renderCards(data);
  else renderDesk(data);
}

// -- memories --------------------------------------------------------------------

function renderMemories(data) {
  const tools = el("div", "memory-tools");
  const search = el("input", "memory-search");
  search.type = "search";
  search.placeholder = "Search memories…";
  search.value = state.search;
  const order = el("select", "memory-order");
  order.title = "Order";
  const fillOrder = () => {
    const searching = Boolean(searchWords().length);
    if (!searching && state.order === "match") state.order = "newest";
    order.innerHTML = "";
    const choices = [
      ["newest", "Newest first"],
      ["oldest", "Oldest first"],
    ];
    if (searching) choices.push(["match", "Best match"]);
    for (const [value, text] of choices) {
      const option = el("option", "", text);
      option.value = value;
      order.appendChild(option);
    }
    order.value = state.order;
  };
  fillOrder();
  search.addEventListener("input", () => {
    const wasSearching = Boolean(searchWords().length);
    state.search = search.value;
    state.limit = PAGE;
    const searching = Boolean(searchWords().length);
    if (searching && !wasSearching) state.order = "match";
    if (searching !== wasSearching) fillOrder();
    renderMemoryList(data, list);
  });
  order.addEventListener("change", () => {
    state.order = order.value;
    state.limit = PAGE;
    renderMemoryList(data, list);
  });
  tools.appendChild(search);
  tools.appendChild(order);
  tools.appendChild(
    button("+ Add memory", () => {
      state.form = { kind: "memory", memory: null };
      render();
    }),
  );
  bodyEl.appendChild(tools);

  if (state.form?.kind === "memory") bodyEl.appendChild(memoryForm(state.form.memory));

  const list = el("ul", "memory-list");
  bodyEl.appendChild(list);
  renderMemoryList(data, list);
}

function searchWords() {
  return state.search.toLowerCase().split(/\s+/).filter(Boolean);
}

/** How well a memory matches the search: more of the words, then more hits. 0 = no match. */
function matchScore(memory, words, phrase) {
  const text = `${memory.header}\n${memory.lines.join("\n")}`.toLowerCase();
  let found = 0;
  let hits = 0;
  for (const word of words) {
    const count = text.split(word).length - 1;
    if (count) found += 1;
    hits += count;
  }
  if (!found) return 0;
  return found * 100 + (words.length > 1 && text.includes(phrase) ? 50 : 0) + Math.min(hits, 49);
}

/** Memories come from the engine oldest first (GM memories before play). */
function orderedMemories(data) {
  const words = searchWords();
  const phrase = words.join(" ");
  let rows = data.memories.map((memory, index) => ({ memory, index, score: 1 }));
  if (words.length) {
    for (const row of rows) row.score = matchScore(row.memory, words, phrase);
    rows = rows.filter((row) => row.score > 0);
  }
  if (state.order === "match") rows.sort((a, b) => b.score - a.score || b.index - a.index);
  else if (state.order === "newest") rows.reverse();
  return rows.map((row) => row.memory);
}

function renderMemoryList(data, list) {
  list.innerHTML = "";
  const shown = orderedMemories(data);
  if (!shown.length) {
    const empty = data.memories.length
      ? "No memory matches that search."
      : "No memories yet. Add starting memories here before play, or play a round.";
    list.appendChild(el("li", "modal-hint", empty));
    return;
  }
  for (const memory of shown.slice(0, state.limit)) list.appendChild(memoryItem(data, memory));
  const left = shown.length - state.limit;
  if (left > 0) {
    const more = el("li", "memory-more");
    more.appendChild(
      button(`Show more (${left} left)`, () => {
        state.limit += PAGE;
        renderMemoryList(data, list);
      }),
    );
    list.appendChild(more);
  }
}

function memoryItem(data, memory) {
  const li = el("li", "memory-item");
  if (state.form?.memory?.uid === memory.uid) li.classList.add("is-editing");
  const head = el("div", "memory-item-head");
  head.appendChild(el("span", "memory-item-header", memory.header));
  const badges = el("span", "memory-badges");
  badges.appendChild(
    memory.importance == null
      ? badge("importance ?", "Not rated yet: the next card update rates it.")
      : badge(`importance ${memory.importance}`, "1 = forgettable, 10 = life-changing."),
  );
  if (memory.recalls) {
    badges.appendChild(
      badge(`found ${memory.recalls}×`, "How many times a lookup brought it back."),
    );
  }
  badges.appendChild(
    memory.hidden
      ? badge("off desk", "Not on the desk right now; a lookup can bring it back.", "is-muted")
      : badge("on desk", "On the desk: the AI sees it every turn.", "is-on"),
  );
  if (memory.gm) badges.appendChild(badge("GM", "Written by the GM in this editor.", "is-gm"));
  if (data.max_memories) {
    badges.appendChild(
      badge(
        `keep ${memory.keep_score}`,
        "Keep score: when there are too many memories, the lowest goes first.",
        "is-muted",
      ),
    );
  }
  head.appendChild(badges);
  li.appendChild(head);

  li.appendChild(el("div", "memory-item-lines", memory.lines.join("\n")));

  const buttons = el("div", "action-list-buttons");
  buttons.appendChild(
    button("Edit", () => {
      state.form = { kind: "memory", memory };
      render();
    }),
  );
  buttons.appendChild(
    button("Remove", async () => {
      const first = memory.lines[0] || "";
      const preview = first.length > 60 ? `${first.slice(0, 60)}…` : first;
      const question = `Remove this memory for good?\n\n${memory.header}\n${preview}`;
      if (!window.confirm(question)) return;
      if (state.form?.memory?.uid === memory.uid) state.form = null;
      await apply(removeAgentMemory(state.agentId, memory.uid));
    }),
  );
  li.appendChild(buttons);
  return li;
}

function field(labelText, input, hint) {
  const wrap = el("label", "modal-field");
  wrap.appendChild(el("span", null, labelText));
  wrap.appendChild(input);
  if (hint) wrap.appendChild(el("small", "modal-field-hint", hint));
  return wrap;
}

function textInput(value, placeholder = "") {
  const input = el("input");
  input.type = "text";
  input.value = value ?? "";
  input.placeholder = placeholder;
  return input;
}

function numberInput(value, min, max) {
  const input = el("input");
  input.type = "number";
  input.min = String(min);
  input.max = String(max);
  input.value = value == null ? "" : String(value);
  return input;
}

function splitNames(text) {
  return text
    .split(",")
    .map((n) => n.trim())
    .filter(Boolean);
}

function memoryForm(memory) {
  const adding = memory == null;
  const gm = adding || memory.gm;
  const form = el("form", "memory-form");
  form.appendChild(el("h3", "memory-form-title", adding ? "New memory" : "Edit memory"));

  const label = textInput(memory?.label ?? "", "Before the move, on Earth");
  if (gm) {
    form.appendChild(
      field("When", label, "Any words. GM memories are listed before everything from play."),
    );
  } else {
    const when = memory.header.split(",").slice(0, 2).join(",");
    form.appendChild(el("p", "modal-hint", `Time comes from play: ${when}.`));
  }
  const area = textInput(memory?.area ?? "", "Home");
  form.appendChild(field("Where", area));
  const withNames = textInput((memory?.with ?? []).join(", "), "Marco, Ava");
  form.appendChild(field("Who was there", withNames, "Names, separated by commas."));
  const lines = el("textarea");
  lines.rows = 4;
  lines.value = (memory?.lines ?? []).join("\n");
  lines.placeholder = "Dad got the job offer on the station.";
  form.appendChild(field("What happened", lines, "One line per thing remembered."));
  const importance = numberInput(memory?.importance ?? 5, 1, 10);
  form.appendChild(
    field(
      "Importance (1–10)",
      importance,
      "Higher is remembered longer when memory is full. A low number suits a short-lived note.",
    ),
  );
  let onDesk = null;
  if (adding) {
    onDesk = el("input");
    onDesk.type = "checkbox";
    const wrap = el("label", "modal-field modal-field-checkbox");
    wrap.appendChild(onDesk);
    const text = "Put it on the desk now (otherwise a lookup finds it when it fits)";
    wrap.appendChild(el("span", null, text));
    form.appendChild(wrap);
  }

  const actions = el("div", "modal-actions");
  const save = el("button", null, adding ? "Add" : "Save");
  save.type = "submit";
  actions.appendChild(save);
  actions.appendChild(
    button("Cancel", () => {
      state.form = null;
      render();
    }),
  );
  form.appendChild(actions);

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fields = {
      area: area.value.trim(),
      lines: lines.value.split("\n"),
      with_names: splitNames(withNames.value),
      importance: Number(importance.value) || 5,
    };
    if (gm) fields.label = label.value.trim();
    let ok;
    if (adding) {
      fields.on_desk = onDesk.checked;
      ok = await applyKeepingForm(addAgentMemory(state.agentId, fields));
    } else {
      ok = await applyKeepingForm(editAgentMemory(state.agentId, memory.uid, fields));
    }
    if (ok) {
      state.form = null;
      render();
    }
  });
  queueMicrotask(() => (gm ? label : lines).focus());
  return form;
}

/** Send a change; on an error keep the form (and what was typed) open. */
async function applyKeepingForm(request) {
  errorEl.textContent = "";
  try {
    const data = await request;
    if (!data?.ok) {
      errorEl.textContent = data?.message || "Something went wrong.";
      return false;
    }
    state.data = data;
    return true;
  } catch (err) {
    errorEl.textContent = String(err.message || err);
    return false;
  }
}

// -- cards -----------------------------------------------------------------------

function renderCards(data) {
  bodyEl.appendChild(
    el(
      "p",
      "modal-hint",
      "What the character thinks of each person and place. Play updates these every few " +
        "rounds; edits here stick until the next update changes them.",
    ),
  );
  const carded = new Set(data.cards.map((c) => c.key));
  const choices = [
    ...data.people.map((p) => ({ ...p, place: false })),
    ...data.places.map((p) => ({ ...p, place: true })),
  ].filter((c) => !carded.has(c.key));

  const tools = el("div", "memory-tools");
  if (choices.length) {
    const pick = el("select");
    for (const choice of choices) {
      const option = el("option", null, choice.place ? `${choice.name} (place)` : choice.name);
      option.value = choice.key;
      pick.appendChild(option);
    }
    tools.appendChild(pick);
    tools.appendChild(
      button("+ Add card", () => {
        const choice = choices.find((c) => c.key === pick.value);
        state.form = {
          kind: "card",
          card: { ...choice, score: 0, summary: "", names: [] },
          adding: true,
        };
        render();
      }),
    );
  }
  bodyEl.appendChild(tools);
  if (state.form?.kind === "card") bodyEl.appendChild(cardForm(state.form.card, state.form.adding));

  const list = el("ul", "memory-list");
  if (!data.cards.length) list.appendChild(el("li", "modal-hint", "No cards yet."));
  const sorted = [...data.cards].sort(
    (a, b) => Number(a.place) - Number(b.place) || a.name.localeCompare(b.name),
  );
  for (const card of sorted) {
    const li = el("li", "memory-item");
    const head = el("div", "memory-item-head");
    head.appendChild(el("span", "memory-item-header", card.name));
    const badges = el("span", "memory-badges");
    if (card.place) badges.appendChild(badge("place", null, "is-muted"));
    else {
      const feeling = `feeling ${card.score > 0 ? "+" : ""}${card.score}`;
      badges.appendChild(badge(feeling, "-10 hates them … +10 loves them."));
    }
    if (card.names.length) {
      badges.appendChild(badge(`also: ${card.names.join(", ")}`, "Other names for this person."));
    }
    head.appendChild(badges);
    li.appendChild(head);
    li.appendChild(el("div", "memory-item-lines", card.summary || "(nothing written yet)"));
    const buttons = el("div", "action-list-buttons");
    buttons.appendChild(
      button("Edit", () => {
        state.form = { kind: "card", card, adding: false };
        render();
      }),
    );
    buttons.appendChild(
      button("Remove", async () => {
        if (!window.confirm(`Remove the card for ${card.name}?`)) return;
        state.form = null;
        await apply(removeAgentMemoryCard(state.agentId, card.key));
      }),
    );
    li.appendChild(buttons);
    list.appendChild(li);
  }
  bodyEl.appendChild(list);
}

function cardForm(card, adding) {
  const form = el("form", "memory-form");
  const heading = `${adding ? "New card" : "Edit card"}: ${card.name}`;
  form.appendChild(el("h3", "memory-form-title", heading));
  const name = textInput(card.name);
  form.appendChild(field("Name", name));
  let score = null;
  let names = null;
  if (!card.place) {
    score = numberInput(card.score, -10, 10);
    form.appendChild(field("Feeling (-10 to +10)", score, "0 is neutral."));
    names = textInput(card.names.join(", "), "Dad, the captain");
    const hint = "What the character also calls them, separated by commas.";
    form.appendChild(field("Other names", names, hint));
  }
  const summary = el("textarea");
  summary.rows = 4;
  summary.value = card.summary;
  form.appendChild(field("What they think", summary));

  const actions = el("div", "modal-actions");
  const save = el("button", null, adding ? "Add" : "Save");
  save.type = "submit";
  actions.appendChild(save);
  actions.appendChild(
    button("Cancel", () => {
      state.form = null;
      render();
    }),
  );
  form.appendChild(actions);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fields = { key: card.key, name: name.value.trim(), summary: summary.value };
    if (score) fields.score = Math.max(-10, Math.min(10, Number(score.value) || 0));
    if (names) fields.names = splitNames(names.value);
    if (await applyKeepingForm(putAgentMemoryCard(state.agentId, fields))) {
      state.form = null;
      render();
    }
  });
  queueMicrotask(() => summary.focus());
  return form;
}

// -- desk ------------------------------------------------------------------------

function renderDesk(data) {
  bodyEl.appendChild(
    el(
      "p",
      "modal-hint",
      "The memory part of the prompt, exactly as the AI gets it now. " +
        "Looking here does not count as remembering.",
    ),
  );
  const pre = el("pre", "prompt-preview-body memory-desk", "Building…");
  bodyEl.appendChild(pre);
  // Built only when asked: it can run a lookup. Changes elsewhere never wait on it.
  void getAgentMemory(state.agentId, { desk: true }).then((fresh) => {
    if (state.tab !== "desk" || !fresh?.ok) return;
    pre.textContent = fresh.desk || "(empty)";
  });
}
