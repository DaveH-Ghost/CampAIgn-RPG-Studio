/** World clock: summary in the initiative bar + GM settings modal. */

import { postWorldClockSkip, putWorldClock } from "./api.js";
import { bindBackdropDismiss } from "./modalDismiss.js";
import { normalizeSnapshot } from "./snapshot.js";
import { showToast } from "./ui.js";

const SECONDS_PER_DAY = 24 * 60 * 60;

const summaryEl = document.getElementById("world-clock-summary");
const configBtn = document.getElementById("world-clock-config");
const backdrop = document.getElementById("world-clock-modal-backdrop");
const enableEl = document.getElementById("world-clock-enable");
const dayEl = document.getElementById("world-clock-day");
const timeEl = document.getElementById("world-clock-time");
const perRoundEl = document.getElementById("world-clock-per-round");
const skipHoursEl = document.getElementById("world-clock-skip-hours");
const skipMinutesEl = document.getElementById("world-clock-skip-minutes");
const skipBtn = document.getElementById("world-clock-skip");
const errorEl = document.getElementById("world-clock-modal-error");
const cancelBtn = document.getElementById("world-clock-modal-cancel");
const saveBtn = document.getElementById("world-clock-modal-save");

/** @type {object | null} */
let lastClock = null;
/** @type {((snapshot: object) => void) | null} */
let onSnapshot = null;

export function renderWorldClock(snapshot) {
  const clock = normalizeSnapshot(snapshot)?.world_clock || null;
  lastClock = clock;
  if (!summaryEl) return;
  const on = Boolean(clock?.enabled);
  summaryEl.classList.toggle("world-clock-summary--on", on);
  summaryEl.textContent = on ? clock.text : "Clock off";
  summaryEl.title = clock
    ? `World clock ${on ? "on" : "off"} · round ${clock.round} · ${formatPerRound(clock.seconds_per_round)} per round`
    : "World clock";
}

function formatPerRound(seconds) {
  const s = Number(seconds) || 0;
  if (s % 60 === 0) return `${s / 60} min`;
  return `${(s / 60).toFixed(2).replace(/\.?0+$/, "")} min`;
}

function fillForm() {
  const clock = lastClock || { enabled: false, seconds: 8 * 3600, seconds_per_round: 300 };
  const seconds = Number(clock.seconds) || 0;
  const inDay = seconds % SECONDS_PER_DAY;
  const hh = String(Math.floor(inDay / 3600)).padStart(2, "0");
  const mm = String(Math.floor((inDay % 3600) / 60)).padStart(2, "0");
  if (enableEl) enableEl.checked = Boolean(clock.enabled);
  if (dayEl) dayEl.value = String(Math.floor(seconds / SECONDS_PER_DAY) + 1);
  if (timeEl) timeEl.value = `${hh}:${mm}`;
  if (perRoundEl) perRoundEl.value = String((Number(clock.seconds_per_round) || 300) / 60);
  if (skipHoursEl) skipHoursEl.value = "0";
  if (skipMinutesEl) skipMinutesEl.value = "0";
  if (errorEl) errorEl.textContent = "";
}

function openModal() {
  fillForm();
  backdrop?.classList.remove("hidden");
}

function closeModal() {
  backdrop?.classList.add("hidden");
  if (errorEl) errorEl.textContent = "";
}

function applyResponse(data) {
  if (data?.snapshot) {
    renderWorldClock(data.snapshot);
    onSnapshot?.(data.snapshot);
  }
}

async function save() {
  const [hh, mm] = String(timeEl?.value || "08:00").split(":").map((v) => Number.parseInt(v, 10));
  const day = Number.parseInt(dayEl?.value || "1", 10);
  const perRound = Math.round(Number(perRoundEl?.value || "5") * 60);
  if (!Number.isFinite(day) || day < 1) {
    errorEl.textContent = "Day must be 1 or more.";
    return;
  }
  if (!Number.isFinite(perRound) || perRound < 1 || perRound > SECONDS_PER_DAY) {
    errorEl.textContent = "Minutes per round must be more than 0 and at most 1440 (24 hours).";
    return;
  }
  try {
    const data = await putWorldClock({
      enabled: Boolean(enableEl?.checked),
      day,
      hour: Number.isFinite(hh) ? hh : 8,
      minute: Number.isFinite(mm) ? mm : 0,
      seconds_per_round: perRound,
    });
    applyResponse(data);
    closeModal();
    showToast(data.message || "World clock saved.");
  } catch (err) {
    errorEl.textContent = err?.message || String(err);
  }
}

async function skip() {
  const hours = Number.parseInt(skipHoursEl?.value || "0", 10) || 0;
  const minutes = Number.parseInt(skipMinutesEl?.value || "0", 10) || 0;
  const seconds = (hours * 60 + minutes) * 60;
  if (seconds <= 0) {
    errorEl.textContent = "Enter how many hours or minutes to skip.";
    return;
  }
  try {
    const data = await postWorldClockSkip(seconds);
    applyResponse(data);
    fillForm();
    showToast(data.message || "Time skipped.");
  } catch (err) {
    errorEl.textContent = err?.message || String(err);
  }
}

export function initWorldClock({ onSnapshotUpdate } = {}) {
  onSnapshot = onSnapshotUpdate || null;
  configBtn?.addEventListener("click", openModal);
  cancelBtn?.addEventListener("click", closeModal);
  saveBtn?.addEventListener("click", () => void save());
  skipBtn?.addEventListener("click", () => void skip());
  bindBackdropDismiss(backdrop, closeModal);
}
