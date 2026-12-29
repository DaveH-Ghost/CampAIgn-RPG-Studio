/**
 * GM memory window (Affinity 3): see what a character remembers and fix it.
 *
 * Shows the desk (the memory part of the prompt), filed memories, people and
 * the latest notebook entries. The GM can add, correct or remove memories and
 * set person notes. Edits are append-only in the engine: a removed memory stays
 * in the save, hidden from the character.
 */

import { getAgentMemory, postAgentMemory } from "./api.js";
import { normalizeSnapshot } from "./snapshot.js";

let getSnapshot = () => null;
let showToast = () => {};
let modalTitle;
let modalForm;
let modalError;
let modalBackdrop;

/** @type {{ id: string, name: string } | null} */
let current = null;
let showHidden = false;

const KINDS = [
  { id: "did", label: "did — something they did" },
  { id: "saw", label: "saw — something they saw or heard happen" },
  { id: "told", label: "told — something someone told them (a claim)" },
  { id: "feels", label: "feels — a feeling about someone (changes the relationship)" },
];

export function initMemoryView(deps) {
  getSnapshot = deps.getSnapshotFn;
  showToast = deps.showToastFn;
  modalTitle = deps.modalTitleEl;
  modalForm = deps.modalFormEl;
  modalError = deps.modalErrorEl;
  modalBackdrop = deps.modalBackdropEl;
}

export async function openMemoryModal(agent) {
  current = { id: agent.id, name: agent.name };
  showHidden = false;
  modalError.textContent = "";
  try {
    const data = await getAgentMemory(agent.id);
    if (!data.ok) {
      showToast(data.message, true);
      return;
    }
    render(data.overview);
  } catch (err) {
    showToast(String(err.message || err), true);
  }
}

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "className") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key === "onClick") node.addEventListener("click", value);
    else node.setAttribute(key, value);
  }
  for (const child of children) {
    if (child != null) node.append(child);
  }
  return node;
}

function button(label, onClick) {
  return el("button", { type: "button", text: label, onClick });
}

function section(title, open, ...content) {
  const details = el("details", { className: "memory-section" });
  details.open = open;
  details.append(el("summary", { text: title }), ...content.filter((c) => c != null));
  return details;
}

function otherAgents() {
  const snap = normalizeSnapshot(getSnapshot());
  return (snap?.agents || [])
    .filter((agent) => agent.id !== current?.id)
    .map((agent) => ({ id: agent.id, name: agent.name }));
}

async function send(body, { reopen = true } = {}) {
  const data = await postAgentMemory({ agent_id: current.id, ...body });
  if (!data.ok) throw new Error(data.message);
  showToast(data.message, false);
  if (reopen) render(data.overview);
  return data;
}

function render(view) {
  modalBackdrop.querySelector(".modal")?.classList.add("modal--wide");
  modalTitle.textContent = `Memory — ${current.name}`;
  modalForm.innerHTML = "";
  modalError.textContent = "";
  modalForm.onsubmit = (e) => e.preventDefault();
  const cancelBtn = document.getElementById("modal-cancel");
  if (cancelBtn) cancelBtn.textContent = "Close";

  const nb = view.notebook;
  const s = view.settings;
  const searchText = view.search.vectors
    ? `memory search on (${view.search.vectors} memories)`
    : "memory search off";
  modalForm.append(
    el("p", {
      className: "modal-hint",
      text:
        `Turn ${view.session_turn} · notebook ${nb.entries} entries (${nb.filed_upto} filed, ` +
        `~${nb.unfiled_tokens} tokens waiting${nb.writer_failed ? ", last filing failed" : ""}) · ` +
        `desk ~${view.desk.tokens} of ${s.desk_budget} tokens · files every ` +
        `${s.writer_interval} own turns · ${searchText}`,
    }),
  );

  modalForm.append(
    section(
      `Desk — the memory part of the prompt, as last built${view.desk.picked_turn != null ? ` (turn ${view.desk.picked_turn})` : ""}; edits show on the character's next turn`,
      false,
      el("pre", { className: "memory-desk", text: view.desk.text || "(empty)" }),
    ),
  );
  modalForm.append(memoriesSection(view));
  modalForm.append(peopleSection(view));
  modalForm.append(notebookSection(view));
  modalBackdrop.classList.remove("hidden");
}

function memoriesSection(view) {
  const all = view.memories;
  const rows = all.filter((m) => showHidden || m.status === "active").slice().reverse();
  const hiddenCount = all.filter((m) => m.status !== "active").length;
  const list = el("ul", { className: "memory-list" });
  for (const memory of rows) {
    const tags = [memory.kind, `importance ${memory.importance}`];
    if (memory.change != null) tags.push(`change ${memory.change > 0 ? "+" : ""}${memory.change}`);
    if (memory.about.length) tags.push(`about ${memory.about.join(", ")}`);
    if (memory.told_by) tags.push(`told by ${memory.told_by}`);
    tags.push(`turn ${memory.turns.join(", ")}`);
    if (memory.on_desk) tags.push("on desk");
    if (memory.status !== "active") tags.push(memory.status);
    const li = el(
      "li",
      { className: `memory-item memory-item--${memory.status}` },
      el("div", { className: "memory-text", text: memory.text }),
      el("small", { className: "memory-tags", text: tags.join(" · ") }),
    );
    if (memory.status === "active") {
      li.append(
        el(
          "span",
          { className: "action-list-buttons" },
          button("Edit", () => openMemoryForm(memory)),
          button("Remove", () => removeMemory(memory)),
        ),
      );
    }
    list.append(li);
  }
  const toggle = el("label", { className: "memory-toggle" });
  const box = el("input", { type: "checkbox" });
  box.checked = showHidden;
  box.addEventListener("change", () => {
    showHidden = box.checked;
    render(view);
  });
  toggle.append(box, ` Show removed, replaced and summed-up memories (${hiddenCount})`);
  const empty = rows.length
    ? null
    : el("p", {
        className: "modal-hint",
        text:
          "No memories yet. Before the game starts, add starting memories (a backstory) with " +
          "Add memory…, and person notes for people they already know. To reuse them, " +
          "save the character as a template with its memory.",
      });
  return section(
    `Memories (${all.filter((m) => m.status === "active").length})`,
    true,
    el("div", { className: "modal-actions" }, button("Add memory…", () => openMemoryForm(null))),
    toggle,
    empty,
    list,
  );
}

function peopleSection(view) {
  const list = el("ul", { className: "memory-list" });
  for (const person of view.people) {
    const feel =
      person.score == null ? "no feelings yet" : `feels ${person.score > 0 ? "+" : ""}${person.score}`;
    const details = [feel, person.stance ? `stance: ${person.stance}` : ""].filter(Boolean);
    list.append(
      el(
        "li",
        { className: "memory-item" },
        el("div", { className: "memory-text", text: `${person.name}: ${person.note || "(no note)"}` }),
        el("small", { className: "memory-tags", text: details.join(" · ") }),
        el(
          "span",
          { className: "action-list-buttons" },
          button("Edit note", () => openNoteForm(person.id, person.name, person.note)),
        ),
      ),
    );
  }
  return section(
    `People (${view.people.length})`,
    false,
    el(
      "div",
      { className: "modal-actions" },
      button("Note about someone new…", () => openNoteForm(null, "", "")),
    ),
    view.people.length ? list : el("p", { className: "modal-hint", text: "Nobody yet." }),
  );
}

function notebookSection(view) {
  const list = el("ul", { className: "memory-list memory-notebook" });
  for (const entry of view.notebook.tail.slice().reverse()) {
    list.append(
      el(
        "li",
        { className: `memory-item${entry.filed ? "" : " memory-item--unfiled"}` },
        el("small", {
          className: "memory-tags",
          text: `turn ${entry.turn} · ${entry.source.replace("_", " ")}${entry.filed ? " · filed" : " · not filed yet"}`,
        }),
        el("div", { className: "memory-text", text: entry.text }),
      ),
    );
  }
  return section(
    `Notebook — latest ${view.notebook.tail.length} of ${view.notebook.entries}`,
    false,
    list,
  );
}

async function removeMemory(memory) {
  if (!window.confirm(`Remove this memory from ${current.name}?\n\n"${memory.text}"\n\nIt stays in the save but the character won't remember it.`)) {
    return;
  }
  try {
    await send({ op: "remove", memory_id: memory.id });
  } catch (err) {
    modalError.textContent = String(err.message || err);
  }
}

function field(labelText, input, hint) {
  const wrap = el("label", { className: "modal-field" }, el("span", { text: labelText }), input);
  if (hint) wrap.append(el("small", { className: "modal-field-hint", text: hint }));
  return wrap;
}

function formPage(title, fields, onSave) {
  modalTitle.textContent = title;
  modalForm.innerHTML = "";
  modalError.textContent = "";
  modalForm.append(...fields);
  const back = button("Back", () => void openMemoryModal(current));
  const save = button("Save", async () => {
    modalError.textContent = "";
    try {
      await onSave();
    } catch (err) {
      modalError.textContent = String(err.message || err);
    }
  });
  modalForm.append(el("div", { className: "modal-actions" }, back, save));
}

function openMemoryForm(memory) {
  const isEdit = memory != null;
  const text = el("textarea", { rows: "3" });
  text.value = memory?.text ?? "";
  const importance = el("input", { type: "number", min: "1", max: "10" });
  importance.value = String(memory?.importance ?? 5);
  const change = el("input", { type: "number", min: "-2", max: "2" });
  change.value = memory?.change != null ? String(memory.change) : "1";
  const fields = [
    field(
      "Memory",
      text,
      'One sentence, as the character would remember it: "Kai gave you the key to the cellar."',
    ),
    field("Importance (1-10)", importance, "6 or more counts as a key memory."),
  ];

  let kind = null;
  let about = null;
  let toldBy = null;
  if (!isEdit) {
    kind = el("select");
    for (const k of KINDS) kind.append(el("option", { value: k.id, text: k.label }));
    about = el("select");
    about.multiple = true;
    toldBy = el("select");
    toldBy.append(el("option", { value: "", text: "(nobody)" }));
    const people = otherAgents();
    about.size = Math.min(Math.max(people.length, 3), 8);
    for (const p of people) {
      about.append(el("option", { value: p.id, text: p.name }));
      toldBy.append(el("option", { value: p.id, text: p.name }));
    }
    fields.unshift(field("Kind", kind));
    fields.push(field("About (people it concerns)", about, "Ctrl-click to pick several."));
    fields.push(field("Told by (for told)", toldBy));
  }
  const changeField = field(
    "Relationship change (-2 to +2, for feels)",
    change,
    "How much this moment changes how they feel about the person.",
  );
  fields.push(changeField);
  const syncChange = () => {
    const k = isEdit ? memory.kind : kind.value;
    changeField.hidden = k !== "feels";
  };
  kind?.addEventListener("change", syncChange);
  syncChange();

  formPage(
    isEdit ? `Correct memory — ${current.name}` : `Add memory — ${current.name}`,
    fields,
    async () => {
      const k = isEdit ? memory.kind : kind.value;
      const body = {
        op: isEdit ? "edit" : "add",
        text: text.value.trim(),
        importance: Number(importance.value),
      };
      if (k === "feels") body.change = Number(change.value);
      if (isEdit) {
        body.memory_id = memory.id;
      } else {
        body.kind = k;
        body.about = [...about.selectedOptions].map((o) => o.value);
        if (toldBy.value) body.told_by = toldBy.value;
      }
      await send(body);
    },
  );
}

function openNoteForm(personId, name, note) {
  const fields = [];
  let pick = null;
  if (!personId) {
    pick = el("select");
    for (const p of otherAgents()) pick.append(el("option", { value: p.id, text: p.name }));
    fields.push(field("Person", pick));
  }
  const text = el("textarea", { rows: "2" });
  text.value = note || "";
  fields.push(
    field(
      "Note",
      text,
      "Who they are to this character and what they're good or bad at (under 35 words).",
    ),
  );
  formPage(`Person note — ${name || current.name}`, fields, async () => {
    await send({ op: "note", person_id: personId || pick.value, note: text.value.trim() });
  });
}
