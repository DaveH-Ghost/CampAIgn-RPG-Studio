/**
 * Generic handler param_fields rendering and CLI emission (Studio 1.4.2).
 */

import { cliQuote } from "./api.js";

/** @param {Record<string, object>} catalogById */
export function formatHandlerSummaryFromCatalog(action, catalogById) {
  const handlerId = action?.handler_id;
  if (!handlerId) return "no handler";
  const params = action?.handler_params || {};
  const entry = catalogById?.[handlerId];
  const template = entry?.summary_template || "";
  let text = template
    ? template.replace(/\{([^{}]+)\}/g, (_, key) => {
        const value = params[key];
        return value == null || value === "" ? "?" : String(value);
      })
    : handlerId;
  const fields = entry?.param_fields || [];
  /** @type {string[]} steps of an addable run (sequence), in order */
  const steps = [];
  for (const field of fields) {
    if (field.type !== "handler_ref") continue;
    const refId = String(params[field.name] || "").trim();
    if (!refId || refId === "none") continue;
    if (field.addable) {
      steps.push(refId);
      continue;
    }
    const short = field.summary_key || field.name;
    text += `; ${short} ${refId}`;
  }
  if (steps.length) {
    text += `, ${steps.length} step${steps.length === 1 ? "" : "s"}: ${groupRepeats(steps)}`;
  }
  return text;
}

/** ["a", "b", "b", "b", "c"] -> "a → b ×3 → c" */
function groupRepeats(ids) {
  const out = [];
  for (const id of ids) {
    const last = out[out.length - 1];
    if (last && last.id === id) last.count += 1;
    else out.push({ id, count: 1 });
  }
  return out.map(({ id, count }) => (count > 1 ? `${id} ×${count}` : id)).join(" → ");
}

/**
 * How a sequence step behaves, from the handler's own description:
 * - handlers named "*_require" only check (refuse without changing anything);
 * - a param field with ``changes_when: "<value>"`` makes a check also change
 *   something when set to that value (use the key up);
 * - a param field with ``refuses_when: "<value>"`` makes a change able to
 *   refuse first when set to that value (refuse if not enough).
 * @param {string} handlerId
 * @param {Record<string, string>} nestedParams
 * @param {object[]} [paramFields]
 * @returns {"check" | "check_then_change" | "change"}
 */
export function stepKind(handlerId, nestedParams, paramFields = []) {
  const isSet = (field, key) =>
    field[key] != null &&
    String(nestedParams[field.name] ?? field.default ?? "") === String(field[key]);
  if (/_require$/.test(handlerId)) {
    return paramFields.some((f) => isSet(f, "changes_when")) ? "check_then_change" : "check";
  }
  return paramFields.some((f) => isSet(f, "refuses_when")) ? "check_then_change" : "change";
}

/**
 * Warnings for checks placed after a step that already changed something
 * (that change is not undone when the check refuses).
 * @param {{ n: number, id: string, params: Record<string, string>, fields?: object[] }[]} steps
 */
export function sequenceOrderWarnings(steps) {
  const warnings = [];
  let firstChange = null;
  for (const step of steps) {
    const kind = stepKind(step.id, step.params, step.fields);
    if (kind !== "change" && firstChange) {
      const earlier = `step ${firstChange.n} (${firstChange.id})`;
      warnings.push(
        `Step ${step.n} (${step.id}) can refuse, but ${earlier} runs before it and is not undone. Move checks to the top.`,
      );
    }
    if (kind !== "check" && !firstChange) firstChange = step;
  }
  return warnings;
}

/**
 * @param {HTMLElement} host
 * @param {object[]} fields
 * @param {{
 *   params: Record<string, string>,
 *   areas: string[],
 *   templates?: { id: string, kind?: string, name?: string }[],
 *   catalogById: Record<string, object>,
 *   namePrefix?: string,
 *   parentHandlerId?: string,
 *   onChange?: () => void,
 *   attachTemplateHelp?: (labelEl: HTMLElement) => void,
 * }} ctx
 */
export function renderParamFields(host, fields, ctx) {
  const {
    params,
    areas,
    templates = [],
    catalogById,
    namePrefix = "",
    onChange,
    attachTemplateHelp,
  } = ctx;
  /** @type {HTMLElement[]} steps of an "addable" run (sequence), in order */
  let addableRun = [];
  const flushAddable = () => {
    if (addableRun.length) renderAddStepButton(host, addableRun, ctx);
    addableRun = [];
  };
  for (const field of fields || []) {
    const type = field.type || "text";
    if (type === "handler_ref") {
      const wrap = renderHandlerRefField(host, field, ctx);
      if (field.addable) {
        const filled = String(params[namePrefix + field.name] || "none") !== "none";
        wrap.dataset.filled = filled ? "1" : "";
        addableRun.push(wrap);
      } else {
        flushAddable();
      }
      continue;
    }
    flushAddable();
    const wrap = document.createElement("label");
    wrap.className = "modal-field";
    const label = document.createElement("span");
    label.className = "modal-field-label-row";
    label.textContent = field.label || field.name;
    if (field.template_vars && attachTemplateHelp) {
      attachTemplateHelp(label);
    }
    wrap.appendChild(label);

    const paramName = namePrefix + field.name;
    let input;
    if (type === "textarea") {
      input = document.createElement("textarea");
      input.rows = 2;
      input.value = params[paramName] ?? field.default ?? "";
    } else if (type === "select") {
      input = document.createElement("select");
      for (const opt of field.options || []) {
        const o = document.createElement("option");
        const value = typeof opt === "string" ? opt : opt.value;
        const lab = typeof opt === "string" ? opt : opt.label || opt.value;
        o.value = value;
        o.textContent = lab;
        if (String(params[paramName] ?? field.default ?? "") === String(value)) {
          o.selected = true;
        }
        input.appendChild(o);
      }
    } else if (type === "area_id") {
      input = document.createElement("select");
      const allowEmpty = field.optional || !field.required;
      const current = params[paramName] ?? field.default ?? (allowEmpty ? "" : (areas[0] ?? ""));
      if (allowEmpty) {
        const empty = document.createElement("option");
        empty.value = "";
        empty.textContent = field.empty_label || "(default)";
        input.appendChild(empty);
      }
      for (const areaId of areas) {
        const o = document.createElement("option");
        o.value = areaId;
        o.textContent = areaId;
        if (areaId === current) o.selected = true;
        input.appendChild(o);
      }
      if (allowEmpty && current === "") {
        input.value = "";
      }
    } else if (type === "template_id") {
      input = document.createElement("select");
      const kindFilter = field.kind || "";
      const choices = (templates || []).filter((t) => !kindFilter || t.kind === kindFilter);
      const current = params[paramName] ?? field.default ?? choices[0]?.id ?? "";
      if (!choices.length) {
        const empty = document.createElement("option");
        empty.value = "";
        empty.textContent = "(no object templates — save one in Templates first)";
        input.appendChild(empty);
      }
      for (const tmpl of choices) {
        const o = document.createElement("option");
        o.value = tmpl.id;
        // Show display name first; id is the library stem (json filename without .json).
        const filename = tmpl.filename || `${tmpl.id}.json`;
        o.textContent = tmpl.name ? `${tmpl.name} (${filename})` : filename;
        if (tmpl.id === current) o.selected = true;
        input.appendChild(o);
      }
      if (current && ![...input.options].some((o) => o.value === current)) {
        const o = document.createElement("option");
        o.value = current;
        o.textContent = `${current} (missing from library)`;
        o.selected = true;
        input.appendChild(o);
      }
    } else if (type === "coord") {
      const row = document.createElement("div");
      row.className = "action-dest-row";
      const raw = String(params[paramName] ?? field.default ?? "0,0");
      const [x0, y0] = raw.split(",");
      for (const [suffix, val, lab] of [
        ["_x", (x0 || "0").trim(), "X"],
        ["_y", (y0 || "0").trim(), "Y"],
      ]) {
        const cell = document.createElement("label");
        cell.className = "modal-field action-dest-coord";
        const span = document.createElement("span");
        span.textContent = lab;
        cell.appendChild(span);
        const num = document.createElement("input");
        num.type = "number";
        num.name = `${paramName}${suffix}`;
        num.value = val;
        if (onChange) num.addEventListener("change", onChange);
        cell.appendChild(num);
        row.appendChild(cell);
      }
      wrap.appendChild(row);
      host.appendChild(wrap);
      continue;
    } else {
      input = document.createElement("input");
      input.type = type === "number" ? "number" : "text";
      input.value = params[paramName] ?? field.default ?? "";
    }
    input.name = paramName;
    if (field.placeholder) input.placeholder = field.placeholder;
    if (field.required) input.required = true;
    if (onChange) input.addEventListener("change", onChange);
    wrap.appendChild(input);
    host.appendChild(wrap);
  }
  flushAddable();
}

/**
 * Show step 1 and every filled step; hide the rest behind an "Add step" button.
 * @param {HTMLElement} host
 * @param {HTMLElement[]} steps
 * @param {{ onChange?: () => void, catalogById?: Record<string, object>, namePrefix?: string }} ctx
 */
function renderAddStepButton(host, steps, ctx) {
  let lastFilled = 0;
  steps.forEach((wrap, i) => {
    if (wrap.dataset.filled) lastFilled = i;
  });
  steps.forEach((wrap, i) => {
    wrap.hidden = i > lastFilled;
  });
  const button = document.createElement("button");
  button.type = "button";
  button.className = "action-add-step";
  button.textContent = "+ Add step";
  const warning = document.createElement("p");
  warning.className = "action-step-warning";
  warning.setAttribute("role", "status");
  const readSteps = () =>
    steps
      .map((wrap, i) => {
        const id = wrap.querySelector("select")?.value || "none";
        const prefix = `${ctx.namePrefix || ""}${i + 1}_`;
        /** @type {Record<string, string>} */
        const nested = {};
        for (const el of wrap.querySelectorAll("[name]")) {
          if (el.name.startsWith(prefix)) nested[el.name.slice(prefix.length)] = el.value;
        }
        const fields = ctx.catalogById?.[id]?.param_fields || [];
        return { n: i + 1, id, params: nested, fields };
      })
      .filter((step) => step.id !== "none");
  const sync = () => {
    button.hidden = !steps.some((wrap) => wrap.hidden);
    const warnings = sequenceOrderWarnings(readSteps());
    warning.textContent = warnings.join(" ");
    warning.hidden = !warnings.length;
  };
  for (const wrap of steps) wrap.addEventListener("change", sync);
  button.addEventListener("click", () => {
    const next = steps.find((wrap) => wrap.hidden);
    if (next) {
      next.hidden = false;
      next.querySelector("select")?.focus();
    }
    sync();
    if (ctx.onChange) ctx.onChange();
  });
  steps[steps.length - 1].after(button, warning);
  sync();
}

function renderHandlerRefField(host, field, ctx) {
  const {
    params,
    catalogById,
    namePrefix = "",
    onChange,
    areas,
    templates = [],
    attachTemplateHelp,
  } = ctx;
  const paramName = namePrefix + field.name;
  // Nested prefixes add up: a sequence inside another handler's "pass_" step
  // names its step params pass_1_..., not 1_....
  const prefix = namePrefix + (field.param_prefix || "");
  const exclude = new Set(field.exclude_handlers || []);
  if (field.exclude_self && ctx.parentHandlerId) {
    exclude.add(ctx.parentHandlerId);
  }

  const wrap = document.createElement("div");
  wrap.className = "action-followup-fields";

  const labelWrap = document.createElement("label");
  labelWrap.className = "modal-field";
  const label = document.createElement("span");
  label.textContent = field.label || field.name;
  labelWrap.appendChild(label);
  const select = document.createElement("select");
  select.name = paramName;
  const none = document.createElement("option");
  none.value = "none";
  none.textContent = "None";
  select.appendChild(none);
  const current = String(params[paramName] || "none");
  for (const id of Object.keys(catalogById || {}).sort()) {
    if (exclude.has(id)) continue;
    const entry = catalogById[id];
    const opt = document.createElement("option");
    opt.value = id;
    opt.textContent = entry.description ? `${id} — ${entry.description}` : id;
    if (id === current) opt.selected = true;
    select.appendChild(opt);
  }
  if (current !== "none" && ![...select.options].some((o) => o.value === current)) {
    const opt = document.createElement("option");
    opt.value = current;
    opt.textContent = current;
    opt.selected = true;
    select.appendChild(opt);
  }
  labelWrap.appendChild(select);
  wrap.appendChild(labelWrap);

  const nestedHost = document.createElement("div");
  nestedHost.className = "action-followup-nested";
  wrap.appendChild(nestedHost);

  const syncNested = () => {
    nestedHost.innerHTML = "";
    const refId = select.value;
    if (!refId || refId === "none") return;
    const entry = catalogById[refId];
    const nestedFields = entry?.param_fields || [];
    if (!nestedFields.length) return;
    renderParamFields(nestedHost, nestedFields, {
      params,
      areas,
      templates,
      catalogById,
      namePrefix: prefix,
      onChange,
      attachTemplateHelp,
      parentHandlerId: refId,
    });
  };
  select.addEventListener("change", () => {
    syncNested();
    if (onChange) onChange();
  });
  syncNested();
  host.appendChild(wrap);
  return wrap;
}

/**
 * @param {HTMLFormElement} form
 * @param {object[]} fields
 * @param {Record<string, object>} catalogById
 * @param {string} [namePrefix]
 */
export function collectHandlerParams(form, fields, catalogById, namePrefix = "") {
  /** @type {Record<string, string>} */
  const out = {};
  for (const field of fields || []) {
    const type = field.type || "text";
    const paramName = namePrefix + field.name;
    if (type === "coord") {
      const x = form.elements[`${paramName}_x`]?.value?.trim() ?? "0";
      const y = form.elements[`${paramName}_y`]?.value?.trim() ?? "0";
      out[paramName] = `${x},${y}`;
      continue;
    }
    if (type === "handler_ref") {
      const refId = form.elements[paramName]?.value?.trim() || "none";
      if (!refId || refId === "none") continue;
      out[paramName] = refId;
      const prefix = namePrefix + (field.param_prefix || "");
      const nestedFields = catalogById[refId]?.param_fields || [];
      Object.assign(out, collectHandlerParams(form, nestedFields, catalogById, prefix));
      continue;
    }
    const el = form.elements[paramName];
    if (!el) continue;
    const value = String(el.value ?? "").trim();
    if (value !== "") out[paramName] = value;
  }
  return out;
}

/** Emit CLI tokens for handler params (already validated by engine). */
export function handlerParamsToCliParts(params) {
  const parts = [];
  for (const [key, value] of Object.entries(params || {})) {
    if (value == null || String(value).trim() === "") continue;
    parts.push(key, cliQuote(String(value)));
  }
  return parts;
}
