/**
 * The AI reply's "reasoning" key (private thoughts) on or off for this game.
 */

import { putReasoningField } from "./api.js";

let select;
let showToast = () => {};
let onUpdatedFn = async () => {};

export function initReasoningField({ selectEl, showToastFn, onUpdatedFn: onUpdated }) {
  select = selectEl;
  if (!select) return;
  showToast = showToastFn;
  onUpdatedFn = onUpdated ?? onUpdatedFn;
  select.addEventListener("change", () => {
    saveReasoningField();
  });
}

export function syncReasoningFieldFromSnapshot(snapshot) {
  if (!select || !snapshot) return;
  if (document.activeElement === select) return;
  select.value = snapshot.reasoning_field === false ? "off" : "on";
}

async function saveReasoningField() {
  const enabled = select.value !== "off";
  try {
    const data = await putReasoningField(enabled);
    if (!data.ok) {
      showToast(data.message || "Failed to update the reasoning field.", true);
      return;
    }
    showToast(enabled ? "AI replies include private thoughts." : "AI replies skip private thoughts.", false);
    await onUpdatedFn(data.snapshot ?? null);
  } catch (err) {
    showToast(err.message || String(err), true);
  }
}
