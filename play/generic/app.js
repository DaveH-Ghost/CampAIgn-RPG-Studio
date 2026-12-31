/**
 * /play/generic — player-scoped grid client (Studio 2.1.0).
 */

import { hasAppearance, resolveAppearanceUrl } from "/static/appearance.js?v=2.1.0";
import { CELL_SIZE, initGridViewport, maybeCenterGrid } from "/static/gridViewport.js?v=2.1.0";
import { asArray, isMultiTileObject, objectFootprintSize, objectOccupiesTile } from "/static/snapshot.js?v=2.1.0";
import {
  buildPlayTurn,
  clearSeatToken,
  fetchPlayerView,
  loadSeatToken,
  postPlayerAnswer,
  postPlayerAutoStop,
  postPlayerTurn,
} from "/play/generic/assets/api.js?v=2.1.0";
import { renderSceneDecorations } from "/play/generic/assets/decorations.js?v=2.1.0";

const statusEl = document.getElementById("play-status");
const subtitleEl = document.getElementById("play-subtitle");
const noSeatEl = document.getElementById("play-no-seat");
const youEl = document.getElementById("play-you");
const youSheetEl = document.getElementById("play-you-sheet");
const historyEl = document.getElementById("play-history");
const historyEmptyEl = document.getElementById("play-history-empty");
const visionEl = document.getElementById("play-vision");
const inventoryEl = document.getElementById("play-inventory");
const inventoryEmptyEl = document.getElementById("play-inventory-empty");
const resourcesEl = document.getElementById("play-resources");
const resourcesEmptyEl = document.getElementById("play-resources-empty");
const gridViewportEl = document.getElementById("grid-viewport");
const gridWorldEl = document.getElementById("grid-world");
const gridEl = document.getElementById("grid");
const gridOverlayEl = document.getElementById("grid-overlay");
const gridViewportBackgroundEl = document.getElementById("grid-viewport-background");
const gridSpritesEl = document.getElementById("grid-sprites");
const gridLinesEl = document.getElementById("grid-lines");
const menuEl = document.getElementById("context-menu");
const toastEl = document.getElementById("toast");
const modalBackdrop = document.getElementById("play-modal-backdrop");
const modalTitle = document.getElementById("play-modal-title");
const modalForm = document.getElementById("play-modal-form");
const modalError = document.getElementById("play-modal-error");
const modalCancel = document.getElementById("play-modal-cancel");
const turnDockEl = document.querySelector(".play-turn-dock");
const composerForm = document.getElementById("play-composer");
const composerMode = document.getElementById("play-composer-mode");
const composerFields = document.getElementById("play-composer-fields");
const composerSay = document.getElementById("play-composer-say");
const composerEmote = document.getElementById("play-composer-emote");
const composerEmoteEveryone = document.getElementById("play-composer-emote-everyone");
const composerSend = document.getElementById("play-composer-send");
const pendingChipsEl = document.getElementById("play-pending-chips");
const pendingEmptyEl = document.getElementById("play-pending-empty");
const pendingClearBtn = document.getElementById("play-pending-clear");
const speechBar = document.getElementById("play-speech-bar");
const speechShout = document.getElementById("play-speech-shout");
const speechTo = document.getElementById("play-speech-to");
const speechTone1 = document.getElementById("play-speech-tone-1");
const speechTone2 = document.getElementById("play-speech-tone-2");

let seatToken = loadSeatToken();
/** @type {object | null} */
let lastView = null;
let turnBusy = false;
/** @type {EventSource | null} */
let viewStream = null;

/** @type {{ move: { value: string, label: string } | null, look: { value: string, label: string } | null, action: { kind: string, verb: string, target?: string, label: string } | null }} */
let pending = { move: null, look: null, action: null };
/** Which claim on the action slot is newer: queued interact/verb, or typed emote. */
let actionSlotOwner = /** @type {"queue" | "emote" | null} */ (null);
/** Who a say goes to (agent ids); starts as whoever you spoke to last turn. */
let sayTo = new Set();
/** True once the player picked people themselves (keeps the pick across views). */
let sayToPicked = false;

function syncComposerMode() {
  const mode =
    composerMode?.value === "emote" || composerMode?.value === "both"
      ? composerMode.value
      : "say";
  if (composerMode && composerMode.value !== mode) composerMode.value = mode;
  composerFields?.setAttribute("data-mode", mode);
  speechBar?.classList.toggle("hidden", mode === "emote");
  syncSpeechSend();
}

function fillSelect(select, words, blankLabel) {
  if (!select || select.options.length) return;
  if (blankLabel) {
    const blank = document.createElement("option");
    blank.value = "";
    blank.textContent = blankLabel;
    select.appendChild(blank);
  }
  for (const word of words) {
    const option = document.createElement("option");
    option.value = word;
    option.textContent = word;
    select.appendChild(option);
  }
}

/** People here as toggle buttons; the Everyone box hides them (the whole area hears). */
function renderSpeechBar(view) {
  const speech = view?.speech;
  if (!speech || !speechTo) return;
  fillSelect(speechTone1, asArray(speech.tone_words), "tone");
  fillSelect(speechTone2, asArray(speech.tone_words), "tone");
  const people = asArray(speech.people);
  const here = new Set(people.map((p) => p.id));
  sayTo = new Set([...sayTo].filter((id) => here.has(id)));
  if (!sayToPicked && !sayTo.size) {
    for (const id of asArray(speech.last_to)) if (here.has(id)) sayTo.add(id);
  }
  speechTo.textContent = "";
  const label = document.createElement("span");
  label.className = "play-speech-to-label";
  label.textContent = "To:";
  speechTo.appendChild(label);
  if (!people.length) {
    const none = document.createElement("span");
    none.className = "play-speech-none";
    none.textContent = "nobody here";
    speechTo.appendChild(none);
  }
  for (const person of people) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "play-speech-person";
    btn.textContent = person.name;
    btn.setAttribute("aria-pressed", sayTo.has(person.id) ? "true" : "false");
    btn.addEventListener("click", () => {
      if (sayTo.has(person.id)) sayTo.delete(person.id);
      else sayTo.add(person.id);
      sayToPicked = true;
      btn.setAttribute("aria-pressed", sayTo.has(person.id) ? "true" : "false");
      syncSpeechSend();
    });
    speechTo.appendChild(btn);
  }
  syncShout();
}

function syncShout() {
  speechTo?.classList.toggle("hidden", Boolean(speechShout?.checked));
  syncSpeechSend();
}

/** A say needs someone to talk to: Send waits until someone is picked (or Everyone). */
function speechBlocked() {
  return Boolean(visibleSayText()) && !speechShout?.checked && sayTo.size === 0;
}

function syncSpeechSend() {
  if (!composerSend || composerSend.classList.contains("is-waiting-turn")) return;
  const active = Boolean(seatToken) && !turnBusy && lastView?.can_act !== false;
  if (!active) return;
  const blocked = speechBlocked();
  composerSend.disabled = blocked;
  composerSend.title = blocked ? "Pick who you're talking to, or tick Everyone." : "";
}

function resetSpeechExtras() {
  if (speechShout) speechShout.checked = false;
  if (speechTone1) speechTone1.value = "";
  if (speechTone2) speechTone2.value = "";
  syncShout();
}

function setComposerEnabled(enabled) {
  composerForm?.classList.toggle("is-disabled", !enabled);
  turnDockEl?.classList.toggle("is-disabled", !enabled);
  if (composerMode) composerMode.disabled = !enabled;
  if (composerSay) composerSay.disabled = !enabled;
  if (composerEmote) composerEmote.disabled = !enabled;
  if (composerSend) {
    composerSend.disabled = !enabled;
    composerSend.classList.remove("is-waiting-turn");
    composerSend.title = enabled ? "" : composerSend.title;
  }
  if (pendingClearBtn) pendingClearBtn.disabled = !enabled;
}

function syncActingState(view) {
  const canAct = view?.can_act !== false;
  const active = Boolean(seatToken) && !turnBusy;
  const waiting =
    view?.initiative_enabled && !canAct && view?.initiative_current?.agent_name;
  composerForm?.classList.toggle("is-disabled", !active);
  turnDockEl?.classList.remove("is-disabled");
  if (composerMode) composerMode.disabled = !active;
  if (composerSay) composerSay.disabled = !active;
  if (composerEmote) composerEmote.disabled = !active;
  if (composerSend) {
    const waitingTurn = active && !canAct;
    composerSend.disabled = !active || !canAct;
    composerSend.classList.toggle("is-waiting-turn", waitingTurn);
    composerSend.title = waitingTurn ? "It is not your turn." : "";
  }
  if (pendingClearBtn) pendingClearBtn.disabled = !active;
  syncSpeechSend();
  if (statusEl) {
    if (waiting) {
      statusEl.textContent = `Waiting for ${view.initiative_current.agent_name}…`;
    } else if (view) {
      statusEl.textContent = view.world_clock
        ? `${view.world_clock} · ${view.area_id ?? ""}`
        : `Turn ${view.session_turn ?? "?"} · ${view.area_id ?? ""}`;
    }
  }
}

function truncateChip(text, max = 36) {
  const s = String(text || "").trim();
  if (s.length <= max) return s;
  return `${s.slice(0, max - 1)}…`;
}

function clearPending({ keepText = true } = {}) {
  pending = { move: null, look: null, action: null };
  actionSlotOwner = null;
  if (!keepText) {
    if (composerSay) composerSay.value = "";
    if (composerEmote) composerEmote.value = "";
    if (composerEmoteEveryone) composerEmoteEveryone.checked = false;
  }
  renderPending();
}

function renderPending() {
  if (!pendingChipsEl || !pendingEmptyEl || !pendingClearBtn) return;
  pendingChipsEl.innerHTML = "";
  const chips = [];
  if (pending.move) {
    chips.push({ slot: "move", label: `Move · ${pending.move.label}` });
  }
  if (pending.look) {
    chips.push({ slot: "look", label: `Look · ${pending.look.label}` });
  }
  if (pending.action) {
    chips.push({ slot: "action", label: pending.action.label });
  }
  if (!chips.length) {
    pendingEmptyEl.classList.remove("hidden");
    pendingClearBtn.classList.add("hidden");
    return;
  }
  pendingEmptyEl.classList.add("hidden");
  pendingClearBtn.classList.remove("hidden");
  for (const chip of chips) {
    const el = document.createElement("span");
    el.className = "play-pending-chip";
    el.dataset.slot = chip.slot;
    const label = document.createElement("span");
    label.className = "play-pending-chip-label";
    label.textContent = truncateChip(chip.label);
    label.title = chip.label;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "play-pending-chip-remove";
    remove.setAttribute("aria-label", `Remove ${chip.slot}`);
    remove.textContent = "×";
    remove.addEventListener("click", (e) => {
      e.stopPropagation();
      clearPendingSlot(chip.slot);
    });
    el.appendChild(label);
    el.appendChild(remove);
    pendingChipsEl.appendChild(el);
  }
}

function clearPendingSlot(slot) {
  if (slot === "move") pending.move = null;
  if (slot === "look") pending.look = null;
  if (slot === "action") {
    pending.action = null;
    if (actionSlotOwner === "queue") actionSlotOwner = null;
  }
  renderPending();
}

function queueMove(value, label) {
  pending.move = { value: String(value), label: String(label) };
  renderPending();
}

function queueLook(value, label) {
  pending.look = { value: String(value), label: String(label) };
  renderPending();
}

/**
 * @param {{ kind: "interact" | "verb", verb: string, target?: string, label: string }} spec
 */
function queueAction(spec) {
  if (pending.action && pending.action.label !== spec.label) {
    showToast(`Replaced action with ${spec.label}`);
  }
  const emoteText = String(composerEmote?.value || "").trim();
  if (emoteText) {
    showToast("Queued action replaces emote on Send (unless you edit emote again).");
  }
  pending.action = {
    kind: spec.kind,
    verb: String(spec.verb),
    target: spec.target != null ? String(spec.target) : undefined,
    label: String(spec.label),
  };
  actionSlotOwner = "queue";
  renderPending();
}

function onEmoteEdited() {
  if (String(composerEmote?.value || "").trim()) {
    actionSlotOwner = "emote";
  } else if (actionSlotOwner === "emote") {
    actionSlotOwner = pending.action ? "queue" : null;
  }
}

function showToast(message, isError = false) {
  if (!toastEl) return;
  toastEl.textContent = message;
  toastEl.classList.toggle("toast-error", Boolean(isError));
  toastEl.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => toastEl.classList.add("hidden"), 3200);
}

function hideMenu() {
  menuEl?.classList.add("hidden");
  menuEl && (menuEl.innerHTML = "");
}

/** "downed, frail" → "Downed · Frail" for the top of a character's menu. */
function statusMenuLine(entity) {
  const words = Array.isArray(entity?.status) ? [...entity.status] : [];
  if (entity?.asleep) words.push("asleep");
  return words.map((w) => String(w).charAt(0).toUpperCase() + String(w).slice(1)).join(" · ");
}

function showMenu(x, y, items) {
  if (!menuEl) return;
  menuEl.innerHTML = "";
  for (const item of items) {
    if (item.hidden) continue;
    if (item.info) {
      const info = document.createElement("div");
      info.className = "context-menu-info";
      info.textContent = item.info;
      menuEl.appendChild(info);
      continue;
    }
    if (item.sep) {
      const sep = document.createElement("div");
      sep.className = "context-menu-sep";
      menuEl.appendChild(sep);
      continue;
    }
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "context-menu-item";
    btn.textContent = item.label;
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      hideMenu();
      item.action?.();
    });
    menuEl.appendChild(btn);
  }
  menuEl.classList.remove("hidden");
  const pad = 4;
  const mw = menuEl.offsetWidth;
  const mh = menuEl.offsetHeight;
  menuEl.style.left = `${Math.min(x, window.innerWidth - mw - pad)}px`;
  menuEl.style.top = `${Math.min(y, window.innerHeight - mh - pad)}px`;
}

function closeModal() {
  modalBackdrop?.classList.add("hidden");
  if (modalForm) modalForm.innerHTML = "";
  if (modalError) modalError.textContent = "";
}

/**
 * @param {{ title: string, fields: Array<{name:string,label:string,type?:string,options?:Array<{value:string,label:string}>, rows?:number}>, onSubmit: (data: Record<string,string>) => void | Promise<void> }} opts
 */
function openModal({ title, fields, onSubmit }) {
  if (!modalBackdrop || !modalForm || !modalTitle) return;
  modalTitle.textContent = title;
  modalError.textContent = "";
  modalForm.innerHTML = "";
  for (const field of fields) {
    const label = document.createElement("label");
    const span = document.createElement("span");
    span.textContent = field.label;
    label.appendChild(span);
    let input;
    if (field.type === "select") {
      input = document.createElement("select");
      input.name = field.name;
      for (const opt of field.options || []) {
        const o = document.createElement("option");
        o.value = opt.value;
        o.textContent = opt.label;
        input.appendChild(o);
      }
    } else if (field.type === "textarea") {
      input = document.createElement("textarea");
      input.name = field.name;
      input.rows = field.rows || 3;
    } else {
      input = document.createElement("input");
      input.type = "text";
      input.name = field.name;
    }
    label.appendChild(input);
    modalForm.appendChild(label);
  }
  modalForm.onsubmit = async (e) => {
    e.preventDefault();
    const data = {};
    for (const field of fields) {
      const el = modalForm.elements.namedItem(field.name);
      data[field.name] = el && "value" in el ? String(el.value) : "";
    }
    try {
      modalError.textContent = "";
      await onSubmit(data);
      closeModal();
    } catch (err) {
      modalError.textContent = String(err.message || err);
    }
  };
  modalBackdrop.classList.remove("hidden");
}

function viewAsSnapshot(view) {
  const areaId = view.area_id;
  return {
    active_area_id: areaId,
    active_agent_id: view.agent_id,
    session_turn: view.session_turn,
    areas: {
      [areaId]: {
        grid: view.grid,
        area_description: view.area_description || "",
        objects: asArray(view.objects),
        decorations: asArray(view.decorations),
        recent_events: asArray(view.recent_events),
      },
    },
    agents: asArray(view.agents).map((a) => ({
      ...a,
      area_id: a.area_id || areaId,
    })),
  };
}

function posKey(x, y) {
  return `${x},${y}`;
}

function buildFootprintCoverKeys(objects) {
  const covered = new Set();
  for (const object of asArray(objects)) {
    if (!isMultiTileObject(object)) continue;
    const { width, height } = objectFootprintSize(object);
    const [ax, ay] = object.position;
    for (let dx = 0; dx < width; dx++) {
      for (let dy = 0; dy < height; dy++) {
        if (dx !== 0 || dy !== 0) covered.add(posKey(ax + dx, ay + dy));
      }
    }
  }
  return covered;
}

function createNameChip(entity, kind, isActive) {
  const chip = document.createElement("div");
  chip.className = `chip chip-${kind}${isActive ? " chip-active" : ""}`;
  chip.dataset.kind = kind;
  chip.dataset.id = entity.id;
  chip.title = entity.name;
  chip.textContent = entity.name;
  return chip;
}

function createTokenMarker(entity, kind, isActive) {
  const token = document.createElement("div");
  token.className = `token token-${kind}${isActive ? " token-active" : ""}`;
  token.dataset.kind = kind;
  token.dataset.id = entity.id;
  token.title = entity.name;
  const img = document.createElement("img");
  img.className = "token-img";
  img.src = resolveAppearanceUrl(entity.appearance);
  img.alt = entity.name;
  img.draggable = false;
  img.addEventListener("error", () => {
    token.replaceWith(createNameChip(entity, kind, isActive));
  });
  token.appendChild(img);
  return token;
}

/** Plugin status words (dead, downed, rooted…) → CSS classes and tooltip. */
function applyTokenStatus(marker, entity) {
  const status = Array.isArray(entity.status) ? entity.status : [];
  if (!status.length) return marker;
  for (const word of status) marker.classList.add(`status-${String(word).replace(/[^a-z0-9-]/gi, "")}`);
  marker.title = `${marker.title} — ${status.join(", ")}`;
  return marker;
}

function createEntityMarker(entity, kind, isActive) {
  return applyTokenStatus(
    hasAppearance(entity)
      ? createTokenMarker(entity, kind, isActive)
      : createNameChip(entity, kind, isActive),
    entity,
  );
}

function createFootprintMarker(entity, kind, grid, isActive = false) {
  const marker = document.createElement("div");
  marker.className = `footprint-marker footprint-marker-${kind}${isActive ? " footprint-marker-active" : ""}`;
  marker.dataset.kind = kind;
  marker.dataset.id = entity.id;
  marker.title = entity.name;
  const { width, height } =
    kind === "agent" ? { width: 1, height: 1 } : objectFootprintSize(entity);
  const [ax, ay] = entity.position;
  marker.style.left = `${(ax - grid.min_x) * CELL_SIZE}px`;
  marker.style.top = `${(ay - grid.min_y) * CELL_SIZE}px`;
  marker.style.width = `${width * CELL_SIZE}px`;
  marker.style.height = `${height * CELL_SIZE}px`;
  const inner = createEntityMarker(entity, kind, isActive);
  inner.classList.add("footprint-marker-inner");
  marker.appendChild(inner);
  return marker;
}

function renderGrid(view) {
  const snap = viewAsSnapshot(view);
  const areaId = view.area_id;
  const block = snap.areas[areaId];
  const grid = block?.grid;
  if (!grid) {
    gridEl.innerHTML = "";
    gridOverlayEl.innerHTML = "";
    gridEl.classList.add("grid-empty");
    return;
  }
  gridEl.classList.remove("grid-empty");
  const objects = asArray(view.objects);
  const agents = asArray(view.agents);
  const footprintCover = buildFootprintCoverKeys(objects);
  const width = grid.max_x - grid.min_x + 1;
  const height = grid.max_y - grid.min_y + 1;
  const pixelWidth = width * CELL_SIZE;
  const pixelHeight = height * CELL_SIZE;

  gridEl.style.setProperty("--grid-cols", String(width));
  gridEl.style.setProperty("--grid-rows", String(height));
  gridEl.style.width = `${pixelWidth}px`;
  gridEl.style.height = `${pixelHeight}px`;
  gridEl.innerHTML = "";
  gridOverlayEl.innerHTML = "";
  gridOverlayEl.style.width = `${pixelWidth}px`;
  gridOverlayEl.style.height = `${pixelHeight}px`;

  for (let y = grid.min_y; y <= grid.max_y; y++) {
    for (let x = grid.min_x; x <= grid.max_x; x++) {
      const tile = document.createElement("div");
      tile.className = "tile";
      if (footprintCover.has(posKey(x, y))) tile.classList.add("tile-covered");
      tile.dataset.x = String(x);
      tile.dataset.y = String(y);
      const coord = document.createElement("span");
      coord.className = "tile-coord";
      coord.textContent = `${x},${y}`;
      tile.appendChild(coord);
      gridEl.appendChild(tile);
    }
  }

  for (const object of objects) {
    gridOverlayEl.appendChild(createFootprintMarker(object, "object", grid));
  }
  for (const agent of agents) {
    gridOverlayEl.appendChild(
      createFootprintMarker(agent, "agent", grid, agent.id === view.agent_id),
    );
  }

  renderSceneDecorations(
    {
      grid,
      decorations: asArray(view.decorations),
    },
    {
      gridViewportBackgroundEl,
      gridSpritesEl,
      gridLinesEl,
      gridEl,
    },
  );
  // Center again when the player walks into another area (or its size changes).
  maybeCenterGrid(gridEl, `${areaId}:${grid.min_x},${grid.min_y},${grid.max_x},${grid.max_y}`);
}

function historyMeta(entry) {
  if (entry.source === "you") {
    const kinds = asArray(entry.kinds).filter(Boolean);
    const kindLabel =
      kinds.length > 1
        ? kinds.join(" · ")
        : entry.kind && entry.kind !== "compound"
          ? entry.kind
          : kinds[0] || "";
    const kind = kindLabel ? ` · ${kindLabel}` : "";
    return `You${entry.turn != null ? ` · turn ${entry.turn}` : ""}${kind}`;
  }
  if (entry.source === "event") {
    return entry.turn != null ? `Event · session ${entry.turn}` : "Event";
  }
  const who = entry.actor_name || "Someone";
  return entry.turn != null ? `${who} · session ${entry.turn}` : who;
}

function renderHistory(view, { forceScroll = false } = {}) {
  if (!historyEl || !historyEmptyEl) return;
  const entries = asArray(view.history).filter((e) => String(e?.text || "").trim());
  const stickBottom =
    forceScroll ||
    historyEl.scrollHeight - historyEl.scrollTop - historyEl.clientHeight < 48;
  historyEl.innerHTML = "";
  if (!entries.length) {
    historyEmptyEl.classList.remove("hidden");
    return;
  }
  historyEmptyEl.classList.add("hidden");
  for (const entry of entries) {
    const li = document.createElement("li");
    li.className = `play-history-item ${entry.source || "witness"}`;
    const meta = document.createElement("span");
    meta.className = "play-history-meta";
    meta.textContent = historyMeta(entry);
    li.appendChild(meta);
    li.appendChild(document.createTextNode(String(entry.text).trim()));
    historyEl.appendChild(li);
  }
  if (stickBottom) {
    historyEl.scrollTop = historyEl.scrollHeight;
  }
}

function renderYouSheet(view) {
  if (!youSheetEl) return;
  const stats = asArray(view.stats);
  const skills = asArray(view.skills);
  youSheetEl.innerHTML = "";
  if (!stats.length && !skills.length) {
    youSheetEl.classList.add("hidden");
    return;
  }
  youSheetEl.classList.remove("hidden");

  if (stats.length) {
    const heading = document.createElement("p");
    heading.className = "play-you-sheet-heading";
    heading.textContent = "Stats";
    youSheetEl.appendChild(heading);
    const ul = document.createElement("ul");
    ul.className = "play-you-stats";
    for (const row of stats) {
      const li = document.createElement("li");
      const mod = Number(row.mod) || 0;
      const modText = mod >= 0 ? `+${mod}` : `${mod}`;
      li.textContent = `${row.name} ${row.score} (${modText})`;
      ul.appendChild(li);
    }
    youSheetEl.appendChild(ul);
  }

  const skillsHeading = document.createElement("p");
  skillsHeading.className = "play-you-sheet-heading";
  skillsHeading.textContent = "Skills";
  youSheetEl.appendChild(skillsHeading);
  if (!skills.length) {
    const empty = document.createElement("p");
    empty.className = "play-meta";
    empty.textContent = "(none)";
    youSheetEl.appendChild(empty);
    return;
  }
  const skillsList = document.createElement("ul");
  skillsList.className = "play-you-skills";
  for (const row of skills) {
    const li = document.createElement("li");
    li.textContent = `${row.name} ${row.level}`;
    skillsList.appendChild(li);
  }
  youSheetEl.appendChild(skillsList);
}

function renderSidebar(view, opts = {}) {
  youEl.textContent = `${view.agent_name} (${view.agent_id}) — ${view.area_id} — turn ${view.session_turn ?? "?"}`;
  if (view.hp != null) {
    const maxPart = view.max_hp != null ? `/${view.max_hp}` : "";
    youEl.textContent += ` — HP ${view.hp}${maxPart}`;
  }
  renderYouSheet(view);
  visionEl.textContent = view.passive_vision || "(no vision text)";
  subtitleEl.textContent = `Playing as ${view.agent_name}`;
  renderHistory(view, opts);

  // Rows aimed at a character (Attack Goblin, Untie Mira) live on that
  // character's right-click menu; the Inventory list keeps carried items.
  const agentIds = new Set(asArray(view.agents).map((a) => a.id));
  const assist = asArray(view.assist).filter((row) => !agentIds.has(row.id));
  inventoryEl.innerHTML = "";
  if (!assist.length) {
    inventoryEmptyEl.classList.remove("hidden");
  } else {
    inventoryEmptyEl.classList.add("hidden");
    for (const item of assist) {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = item.label || item.id;
      btn.addEventListener("contextmenu", (e) => {
        e.preventDefault();
        e.stopPropagation();
        showInventoryMenu(e.clientX, e.clientY, item);
      });
      btn.addEventListener("click", (e) => {
        showInventoryMenu(e.clientX, e.clientY, item);
      });
      li.appendChild(btn);
      inventoryEl.appendChild(li);
    }
  }

  renderResources(view);
}

function renderResources(view) {
  if (!resourcesEl || !resourcesEmptyEl) return;
  const resources = asArray(view.resources);
  resourcesEl.innerHTML = "";
  if (!resources.length) {
    resourcesEmptyEl.classList.remove("hidden");
    return;
  }
  resourcesEmptyEl.classList.add("hidden");
  for (const row of resources) {
    const li = document.createElement("li");
    const name = String(row.name || "").trim() || "?";
    const current = row.current != null ? row.current : "?";
    const max = row.max != null ? row.max : "?";
    li.textContent = `${name} ${current}/${max}`;
    resourcesEl.appendChild(li);
  }
}

/** Plugin questions asked outside your turn (accept a surrender?). */
function renderQuestions(view) {
  const host = document.getElementById("play-questions");
  if (!host) return;
  const questions = asArray(view.questions);
  host.innerHTML = "";
  host.classList.toggle("hidden", questions.length === 0);
  for (const question of questions) {
    const card = document.createElement("div");
    card.className = "play-question";
    const text = document.createElement("p");
    text.className = "play-question-text";
    text.textContent = question.text || "";
    card.appendChild(text);
    const row = document.createElement("div");
    row.className = "play-question-options";
    for (const option of asArray(question.options)) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "play-question-btn";
      btn.textContent = option.label || option.id;
      btn.addEventListener("click", async () => {
        for (const b of row.querySelectorAll("button")) b.disabled = true;
        try {
          const result = await postPlayerAnswer(seatToken, question.plugin_id, question.id, option.id);
          showToast(result.message || "Answered.", !result.ok);
          if (result.view) renderView(result.view);
        } catch (err) {
          showToast(err?.message || "Could not send your answer.", true);
          for (const b of row.querySelectorAll("button")) b.disabled = false;
        }
      });
      row.appendChild(btn);
    }
    card.appendChild(row);
    host.appendChild(card);
  }
}

/** Timed actions: what you're busy with (or that you're asleep). */
function renderBusyBar(view) {
  const bar = document.getElementById("play-busy-bar");
  if (!bar) return;
  const text = view?.asleep ? "You're asleep. Someone can wake you." : view?.busy || "";
  bar.textContent = text;
  bar.classList.toggle("hidden", !text);
  if (view?.busy && !view?.asleep) {
    // Quit the timed action early (engine stop verb).
    const stop = document.createElement("button");
    stop.type = "button";
    stop.className = "play-busy-stop";
    stop.textContent = "Stop it";
    stop.addEventListener("click", () =>
      queueAction({ kind: "verb", verb: "stop", target: "", label: "stop what you're doing" }),
    );
    bar.append(" ", stop);
  }
}

/** Auto (GM toggle): show it while on, with a Stop anyone can press. */
function renderAutoBar(view) {
  const bar = document.getElementById("play-auto-bar");
  const text = document.getElementById("play-auto-text");
  if (!bar || !text) return;
  const auto = view?.auto;
  const on = Boolean(auto?.on);
  text.textContent = on
    ? auto.playing
      ? "Auto is playing the round…"
      : auto.note || "Auto is on."
    : auto?.note || "";
  bar.classList.toggle("hidden", !on && !auto?.note);
  const stop = document.getElementById("play-auto-stop");
  if (stop) stop.classList.toggle("hidden", !on);
}

async function onAutoStop() {
  if (!seatToken) return;
  try {
    await postPlayerAutoStop(seatToken);
    showToast("Auto stopped.");
    void refreshView({ quiet: true });
  } catch (err) {
    showToast(String(err?.message || err), true);
  }
}

function renderView(view, opts = {}) {
  try {
    lastView = view;
    renderAutoBar(view);
    renderBusyBar(view);
    renderQuestions(view);
    renderGrid(view);
    renderSidebar(view, opts);
    renderSpeechBar(view);
    syncActingState(view);
  } catch (err) {
    console.error(err);
    statusEl.textContent = `Render failed: ${err?.message || err}`;
    throw err;
  }
}

async function submitTurn(compoundTurn) {
  if (!seatToken || turnBusy) return;
  turnBusy = true;
  setComposerEnabled(false);
  statusEl.textContent = "Submitting turn…";
  try {
    const result = await postPlayerTurn(seatToken, compoundTurn);
    if (!result.ok) {
      if (result.concurrency_limit_exceeded) {
        showToast(
          "LLM concurrency limit — ask the GM to undo and turn off Concurrent LLM calls in Settings.",
          true,
        );
        statusEl.textContent = "Concurrency limit";
        return;
      }
      throw new Error(result.message || "Turn failed.");
    }
    clearPending({ keepText: false });
    resetSpeechExtras();
    if (result.view) renderView(result.view, { forceScroll: true });
    const lines = asArray(result.steps)
      .map((step) => String(step?.result || "").trim())
      .filter(Boolean);
    showToast(lines.length ? lines.join(" · ") : result.message || "Turn applied.");
    if (result.view) syncActingState(result.view);
  } catch (err) {
    if (err.code === 401) {
      clearSeatToken();
      seatToken = null;
      noSeatEl.classList.remove("hidden");
      statusEl.textContent = "Seat expired";
      setComposerEnabled(false);
    }
    if (err.concurrency_limit_exceeded) {
      showToast(
        "LLM concurrency limit — ask the GM to undo and turn off Concurrent LLM calls in Settings.",
        true,
      );
      statusEl.textContent = "Concurrency limit";
      return;
    }
    showToast(String(err.message || err), true);
    throw err;
  } finally {
    turnBusy = false;
    if (seatToken && lastView) syncActingState(lastView);
    else if (!seatToken) setComposerEnabled(false);
  }
}

function composerModeValue() {
  const mode = composerMode?.value;
  if (mode === "emote" || mode === "both") return mode;
  return "say";
}

function visibleSayText() {
  const mode = composerModeValue();
  if (mode === "emote") return "";
  return String(composerSay?.value || "").trim();
}

function visibleEmoteText() {
  const mode = composerModeValue();
  if (mode === "say") return "";
  return String(composerEmote?.value || "").trim();
}

function buildQueuedCompoundTurn() {
  const say = visibleSayText();
  const emote = visibleEmoteText();
  const useEmote = Boolean(emote) && (actionSlotOwner !== "queue" || !pending.action);
  const useQueuedAction = Boolean(pending.action) && (!emote || actionSlotOwner === "queue");

  if (emote && pending.action && actionSlotOwner === "emote") {
    showToast(`Using emote; dropped ${pending.action.label}.`);
  } else if (emote && pending.action && actionSlotOwner === "queue") {
    showToast(`Using ${pending.action.label}; emote ignored (action slot).`);
  }

  /** @type {Parameters<typeof buildPlayTurn>[0]} */
  const opts = { reasoning: "Player turn." };
  if (pending.move) opts.move = pending.move.value;
  if (pending.look) opts.look = pending.look.value;
  if (say && speechShout?.checked) {
    // The Everyone box: the whole area hears it.
    opts.say = say;
    opts.to = ["everyone"];
  } else if (say) {
    opts.say = say;
    opts.to = [...sayTo];
  }
  if (say) {
    opts.tone = [speechTone1?.value, speechTone2?.value].filter(Boolean);
  }

  if (useEmote) {
    opts.action = "emote";
    opts.verb = emote;
    // Unticked, only the people you're talking with see it.
    if (composerEmoteEveryone?.checked) opts.target = "everyone";
  } else if (useQueuedAction && pending.action) {
    opts.action = pending.action.kind;
    opts.verb = pending.action.verb;
    if (pending.action.target) opts.target = pending.action.target;
  } else {
    opts.action = "none";
  }

  const hasContent =
    Boolean(opts.move) ||
    Boolean(opts.look) ||
    Boolean(opts.say) ||
    Boolean(opts.shout) ||
    opts.action !== "none";
  return { opts, hasContent };
}

async function submitComposer() {
  if (!seatToken || turnBusy) return;
  if (lastView?.can_act === false) {
    showToast(lastView.wait_reason || "It is not your turn.", true);
    return;
  }
  if (speechBlocked()) {
    showToast("Pick who you're talking to (To), or tick Everyone for the whole area.", true);
    return;
  }
  const { opts, hasContent } = buildQueuedCompoundTurn();
  if (!hasContent) {
    showToast("Queue a move/look/action or enter say/emote text.", true);
    return;
  }
  try {
    await submitTurn(buildPlayTurn(opts));
    composerSay?.focus();
  } catch {
    /* toast already shown */
  }
}

function enabledActions(object) {
  const detail = object.actions_detail || {};
  const names = asArray(object.actions);
  return names.filter((name) => {
    const meta = detail[name];
    if (!meta) return true;
    if (meta.kind === "trigger") return false;
    if (meta.enabled === false) return false;
    return true;
  });
}

function showTileMenu(x, y, tileX, tileY) {
  showMenu(x, y, [
    {
      label: `Move to ${tileX},${tileY}`,
      action: () => queueMove(`${tileX},${tileY}`, `${tileX},${tileY}`),
    },
  ]);
}

function showObjectMenu(x, y, object) {
  const items = [
    {
      label: `Move to ${object.name}`,
      action: () => queueMove(object.id, object.name),
    },
    {
      label: `Look at ${object.name}`,
      action: () => queueLook(object.id, object.name),
    },
    { sep: true },
  ];
  for (const actionName of enabledActions(object)) {
    items.push({
      label: actionName,
      action: () =>
        queueAction({
          kind: "interact",
          target: object.id,
          verb: actionName,
          label: `${actionName} · ${object.name}`,
        }),
    });
  }
  showMenu(x, y, items);
}

function showAgentMenu(x, y, agent) {
  const items = [];
  const statusLine = statusMenuLine(agent);
  if (statusLine) items.push({ info: statusLine });
  if (agent.id !== lastView?.agent_id) {
    items.push({
      label: `Move to ${agent.name}`,
      action: () => queueMove(agent.id, agent.name),
    });
    items.push({
      label: `Look at ${agent.name}`,
      action: () => queueLook(agent.id, agent.name),
    });
    if (agent.asleep) {
      items.push({
        label: `Wake ${agent.name}`,
        action: () =>
          queueAction({ kind: "verb", verb: "wake", target: agent.id, label: `wake · ${agent.name}` }),
      });
    }
    const talking = asArray(lastView?.speech?.listenable).find((row) => row.id === agent.id);
    if (talking) {
      items.push({
        label: `Listen to ${agent.name} (${talking.talking})`,
        action: () =>
          queueAction({ kind: "listen", verb: "", target: agent.id, label: `listen · ${agent.name}` }),
      });
    }
    const rows = asArray(lastView?.assist).filter((row) => row.id === agent.id);
    if (rows.length) items.push({ sep: true });
    for (const row of rows) {
      const verbs = asArray(row.verbs);
      for (const verb of verbs) {
        const label = verbs.length === 1 ? row.label || verb : `${verb} · ${agent.name}`;
        items.push({
          label,
          action: () =>
            queueAction({
              kind: "verb",
              verb,
              target: row.target || agent.id,
              label: row.label || `${verb} · ${agent.name}`,
            }),
        });
      }
    }
  } else {
    items.push({ label: "(you)", action: () => {}, hidden: false });
    // Actions on yourself (Surrender for your team).
    for (const row of asArray(lastView?.assist).filter((r) => r.id === agent.id)) {
      for (const verb of asArray(row.verbs)) {
        items.push({
          label: row.label || verb,
          action: () => queueAction({ kind: "verb", verb, target: agent.id, label: row.label || verb }),
        });
      }
    }
  }
  showMenu(x, y, items);
}

function showInventoryMenu(x, y, item) {
  const verbs = asArray(item.verbs);
  const items = verbs.map((verb) => {
    if (verb === "give" || verb === "show") {
      return {
        label: verb,
        action: () => openSocialModal(verb, item),
      };
    }
    return {
      label: verb,
      action: () =>
        queueAction({
          kind: "verb",
          verb,
          target: item.id,
          label: `${verb} · ${item.label || item.id}`,
        }),
    };
  });
  if (!items.length) {
    items.push({ label: "(no actions)", action: () => {} });
  }
  showMenu(x, y, items);
}

function openSocialModal(verb, item) {
  const candidates = asArray(lastView?.social_candidates);
  if (!candidates.length) {
    showToast("No agents in give/show reach this turn (move closer).", true);
    return;
  }
  openModal({
    title: `${verb} ${item.label || item.id}`,
    fields: [
      {
        name: "agent_id",
        label: "Agent",
        type: "select",
        options: candidates.map((c) => ({
          value: c.id,
          label: `${c.name} (${c.id})`,
        })),
      },
    ],
    onSubmit: async (data) => {
      const agent = candidates.find((c) => c.id === data.agent_id);
      queueAction({
        kind: "verb",
        verb,
        target: `${data.agent_id} ${item.id}`,
        label: `${verb} · ${item.label || item.id} → ${agent?.name || data.agent_id}`,
      });
    },
  });
}

function tileCoordsFromEvent(e) {
  const tile = e.target?.closest?.(".tile, .tile-line");
  if (tile?.dataset?.x != null) {
    return { x: Number(tile.dataset.x), y: Number(tile.dataset.y) };
  }
  const grid = lastView?.grid;
  if (!grid || !gridEl) return null;
  const rect = gridEl.getBoundingClientRect();
  const relX = e.clientX - rect.left;
  const relY = e.clientY - rect.top;
  if (relX < 0 || relY < 0 || relX >= rect.width || relY >= rect.height) {
    return null;
  }
  const x = grid.min_x + Math.floor(relX / CELL_SIZE);
  const y = grid.min_y + Math.floor(relY / CELL_SIZE);
  if (x < grid.min_x || x > grid.max_x || y < grid.min_y || y > grid.max_y) {
    return null;
  }
  return { x, y };
}

function entitiesAt(tileX, tileY) {
  const agents = asArray(lastView?.agents).filter(
    (a) => Array.isArray(a.position) && a.position[0] === tileX && a.position[1] === tileY,
  );
  const objects = asArray(lastView?.objects).filter((o) => objectOccupiesTile(o, tileX, tileY));
  return { agents, objects };
}

function showStackedTileMenu(x, y, tileX, tileY, at) {
  const items = [
    {
      label: `Move to ${tileX},${tileY}`,
      action: () => queueMove(`${tileX},${tileY}`, `${tileX},${tileY}`),
    },
    { sep: true },
  ];
  for (const agent of at.agents) {
    items.push({
      label: `Agent: ${agent.name}`,
      action: () => showAgentMenu(x, y, agent),
    });
  }
  for (const object of at.objects) {
    items.push({
      label: `Object: ${object.name}`,
      action: () => showObjectMenu(x, y, object),
    });
  }
  showMenu(x, y, items);
}

function onGridContextMenu(e) {
  e.preventDefault();
  hideMenu();
  if (!lastView) return;
  const tile = tileCoordsFromEvent(e);
  if (!tile) return;
  const at = entitiesAt(tile.x, tile.y);
  const count = at.agents.length + at.objects.length;
  if (count > 1) {
    showStackedTileMenu(e.clientX, e.clientY, tile.x, tile.y, at);
    return;
  }
  if (count === 1) {
    if (at.agents[0]) {
      showAgentMenu(e.clientX, e.clientY, at.agents[0]);
      return;
    }
    if (at.objects[0]) {
      showObjectMenu(e.clientX, e.clientY, at.objects[0]);
      return;
    }
  }
  showTileMenu(e.clientX, e.clientY, tile.x, tile.y);
}

function stopViewStream() {
  if (viewStream) {
    viewStream.close();
    viewStream = null;
  }
}

function startViewStream() {
  stopViewStream();
  if (!seatToken || typeof EventSource === "undefined") return;
  const url = `/api/player/stream?seat=${encodeURIComponent(seatToken)}`;
  viewStream = new EventSource(url);
  viewStream.addEventListener("change", () => {
    if (turnBusy) return;
    void refreshView({ quiet: true });
  });
  viewStream.onerror = () => {
    // EventSource reconnects automatically; surface only if seat is gone.
  };
}

async function refreshView({ quiet = false } = {}) {
  if (!seatToken) return;
  if (!quiet) statusEl.textContent = "Loading…";
  try {
    const view = await fetchPlayerView(seatToken);
    renderView(view);
    noSeatEl.classList.add("hidden");
  } catch (err) {
    if (err.code === 401) {
      stopViewStream();
      clearSeatToken();
      seatToken = null;
      noSeatEl.classList.remove("hidden");
      statusEl.textContent = "Seat expired";
      setComposerEnabled(false);
      return;
    }
    if (!quiet) showToast(String(err.message || err), true);
    statusEl.textContent = String(err.message || err);
  }
}

try {
  initGridViewport(gridViewportEl, gridWorldEl);
  syncComposerMode();
  renderPending();
  document.addEventListener("click", () => hideMenu());
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      hideMenu();
      closeModal();
      if (
        document.activeElement === composerSay ||
        document.activeElement === composerEmote
      ) {
        /** @type {HTMLElement} */ (document.activeElement).blur();
      }
    }
  });
  modalCancel?.addEventListener("click", closeModal);
  modalBackdrop?.addEventListener("click", (e) => {
    if (e.target === modalBackdrop) closeModal();
  });
  gridWorldEl?.addEventListener("contextmenu", onGridContextMenu);
  composerMode?.addEventListener("change", syncComposerMode);
  document.getElementById("play-auto-stop")?.addEventListener("click", () => void onAutoStop());
  composerEmote?.addEventListener("input", onEmoteEdited);
  composerSay?.addEventListener("input", syncSpeechSend);
  speechShout?.addEventListener("change", syncShout);
  pendingClearBtn?.addEventListener("click", () => clearPending({ keepText: true }));
  composerForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    void submitComposer();
  });

  if (!seatToken) {
    noSeatEl.classList.remove("hidden");
    statusEl.textContent = "No seat";
    setComposerEnabled(false);
  } else {
    void refreshView().then(() => startViewStream());
  }
} catch (err) {
  console.error(err);
  if (statusEl) statusEl.textContent = `Boot failed: ${err?.message || err}`;
}
