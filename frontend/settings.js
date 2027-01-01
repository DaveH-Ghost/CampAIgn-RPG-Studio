/** Settings modal: LLM config, hosting / player join links, undo length. */

import {
  getHostingSettings,
  getLlmSettings,
  getProviderMenu,
  getUndoSettings,
  putHostingSettings,
  putLlmSettings,
  putProviderChoice,
  putUndoSettings,
} from "./api.js";
import { bindBackdropDismiss } from "./modalDismiss.js";

/** DeepSeek V4 Flash — different catalog ids per provider. */
const DEEPSEEK_V4_FLASH = {
  openrouter: "deepseek/deepseek-v4-flash",
  featherless: "deepseek-ai/DeepSeek-V4-Flash",
};

function normalizeModelId(value) {
  return String(value || "")
    .trim()
    .toLowerCase();
}

function mapDeepSeekV4FlashModel(currentModel, nextProvider) {
  const current = normalizeModelId(currentModel);
  const openrouterId = normalizeModelId(DEEPSEEK_V4_FLASH.openrouter);
  const featherlessId = normalizeModelId(DEEPSEEK_V4_FLASH.featherless);
  if (current !== openrouterId && current !== featherlessId) {
    return null;
  }
  return DEEPSEEK_V4_FLASH[nextProvider] || null;
}

export function initSettings({ showToastFn, onSettingsAppliedFn }) {
  const backdrop = document.getElementById("settings-backdrop");
  const openBtn = document.getElementById("open-settings");
  const closeBtn = document.getElementById("settings-close");
  const providerSelect = document.getElementById("settings-provider");
  const apiKeyInput = document.getElementById("settings-api-key");
  const apiKeyLabel = document.getElementById("settings-api-key-label");
  const keyStatus = document.getElementById("settings-key-status");
  const modelInput = document.getElementById("settings-model");
  const maxTokensInput = document.getElementById("settings-max-input-tokens");
  const warningPercentInput = document.getElementById("settings-input-warning-percent");
  const concurrentLlmInput = document.getElementById("settings-concurrent-llm");
  const forceJsonSelect = document.getElementById("settings-force-json");
  const reasoningSelect = document.getElementById("settings-reasoning");
  const llmSaveBtn = document.getElementById("settings-llm-save");
  const seatTtlInput = document.getElementById("settings-seat-ttl-hours");
  const seatTtlHint = document.getElementById("settings-seat-ttl-hint");
  const listenStatus = document.getElementById("settings-listen-status");
  const remoteHint = document.getElementById("settings-remote-hint");
  const hostingSaveBtn = document.getElementById("settings-hosting-save");
  const undoStepsInput = document.getElementById("settings-undo-steps");
  const undoSaveBtn = document.getElementById("settings-undo-save");
  const errorEl = document.getElementById("settings-error");

  let settingsDefaults = null;

  if (!backdrop || !openBtn) return;

  function setError(message) {
    if (errorEl) errorEl.textContent = message || "";
  }

  function syncProviderHints(provider, defaults) {
    const isFeatherless = provider === "featherless";
    const isLocal = provider === "local";
    if (apiKeyLabel) {
      apiKeyLabel.textContent = isLocal
        ? "Local API key (optional)"
        : isFeatherless
          ? "Featherless API key"
          : "OpenRouter API key";
    }
    if (apiKeyInput) {
      apiKeyInput.placeholder = isLocal
        ? "optional (Ollama ignores it)"
        : isFeatherless
          ? "featherless key"
          : "sk-or-...";
    }
    if (modelInput) {
      const d = defaults || settingsDefaults;
      modelInput.placeholder = isLocal
        ? "local model name, e.g. qwen2.5:7b"
        : isFeatherless
          ? d?.featherless_model || DEEPSEEK_V4_FLASH.featherless
          : d?.openrouter_model || DEEPSEEK_V4_FLASH.openrouter;
    }
  }

  function applyLlmToForm(data) {
    settingsDefaults = data.defaults || settingsDefaults;
    if (providerSelect) providerSelect.value = data.provider || "openrouter";
    if (modelInput) modelInput.value = data.model || "";
    if (maxTokensInput) {
      maxTokensInput.value = String(
        data.max_input_tokens ?? data.defaults?.max_input_tokens ?? 32768,
      );
    }
    if (warningPercentInput) {
      warningPercentInput.value = String(
        data.input_warning_percent ?? data.defaults?.input_warning_percent ?? 90,
      );
    }
    if (concurrentLlmInput) {
      concurrentLlmInput.checked =
        data.concurrent_llm_calls ?? data.defaults?.concurrent_llm_calls ?? true;
    }
    if (forceJsonSelect) {
      forceJsonSelect.value = data.force_json ?? data.defaults?.force_json ?? "auto";
    }
    if (reasoningSelect) {
      reasoningSelect.value = data.reasoning ?? data.defaults?.reasoning ?? "default";
    }
    if (keyStatus) {
      keyStatus.textContent =
        data.provider === "local"
          ? "Local server: base URL comes from LOCAL_LLM_BASE_URL (default http://localhost:11434/v1). API key optional."
          : data.key_configured
            ? "API key configured (*****)."
            : data.provider === "featherless"
              ? "No API key yet. Create one in your account at featherless.ai and paste it above."
              : "No API key yet. Sign up at openrouter.ai, add a little credit, create a key on its Keys page, and paste it above.";
    }
    syncProviderHints(data.provider || "openrouter", data.defaults);
  }

  function applyHostingToForm(data) {
    if (seatTtlInput) {
      const hours = data.seat_ttl_hours ?? data.seat_ttl_hours_default ?? 3;
      seatTtlInput.value = String(hours);
    }
    if (seatTtlHint && data.seat_ttl_hint) {
      seatTtlHint.textContent = data.seat_ttl_hint;
    }
    if (listenStatus) {
      listenStatus.textContent = `Listening on ${data.listen_host}:${data.listen_port} (set via --host / --port or env; restart to change).`;
    }
    if (remoteHint) remoteHint.textContent = data.remote_hint || "";
  }

  function applyUndoToForm(data) {
    if (undoStepsInput) {
      undoStepsInput.value = String(data.undo_steps ?? data.undo_steps_default ?? 20);
    }
  }

  function closeSettings() {
    backdrop.classList.add("hidden");
    setError("");
    if (apiKeyInput) apiKeyInput.value = "";
  }

  const providerSection = document.getElementById("settings-provider-section");
  const providerStatus = document.getElementById("settings-provider-status");
  const providerSelectChoice = document.getElementById("settings-provider-choice");
  const providerDetail = document.getElementById("settings-provider-detail");
  const cachePercentInput = document.getElementById("settings-cache-percent");
  const providerSaveBtn = document.getElementById("settings-provider-save");
  let providerRows = [];

  function money(value) {
    return value === null || value === undefined ? "?" : `$${Number(value).toFixed(3)}`;
  }

  /** Matches BACKUP_COUNT in backend/provider_choice.py. */
  const PROVIDER_BACKUPS = 2;
  let providerMenu = {};

  /** Plain words for OpenRouter's quantization field. */
  function describeQuantization(quant) {
    if (!quant || quant === "unknown") return "Model version: not stated by the provider.";
    if (/fp4|int4|mxfp4|nvfp4/i.test(quant)) return `Model version: ${quant} (compressed; cheaper, may be a little less accurate).`;
    if (/fp8|int8/i.test(quant)) return `Model version: ${quant} (lightly compressed).`;
    return `Model version: ${quant}.`;
  }

  function providerLabel(tag) {
    const row = providerRows.find((r) => r.tag === tag);
    return row ? row.provider_name || row.tag : tag;
  }

  function describeProvider(tag) {
    const row = providerRows.find((r) => r.tag === tag);
    if (!row) {
      providerDetail.textContent =
        "OpenRouter picks, and keeps the game on the same provider while its cache is warm.";
      return;
    }
    const percent = providerMenu.cache_percent ?? 0;
    const input = row.caches
      ? `input ${money(row.input)} (${money(row.cache_read)} when cached, so about ${money(row.blended_input)} at ${percent}% cache)`
      : `input ${money(row.input)} (no caching)`;
    const parts = [
      `${row.provider_name || row.tag}. Per million tokens: ${input}, output ${money(row.output)}.`,
      describeQuantization(row.quantization),
    ];
    if (typeof row.uptime_1d === "number") parts.push(`Uptime today: ${row.uptime_1d.toFixed(1)}%.`);
    const saved = tag === providerMenu.choice && (providerMenu.backups || []).length;
    const at = providerRows.indexOf(row);
    const next = saved
      ? providerMenu.backups.map(providerLabel)
      : providerRows.slice(at + 1, at + 1 + PROVIDER_BACKUPS).map((r) => r.provider_name || r.tag);
    if (next.length) {
      parts.push(
        saved
          ? `Backups saved with this pick: ${next.join(", then ")}.`
          : `If it's busy, the game tries ${next.join(", then ")} next (the next two on this list).`,
      );
    }
    providerDetail.textContent = parts.join(" ");
  }

  function fillProviderMenu(menu) {
    providerMenu = menu;
    providerRows = menu.providers || [];
    const keep = providerSelectChoice.value;
    providerSelectChoice.replaceChildren();
    const auto = document.createElement("option");
    auto.value = "";
    auto.textContent = "Let OpenRouter choose (default)";
    providerSelectChoice.append(auto);
    for (const row of providerRows) {
      const opt = document.createElement("option");
      opt.value = row.tag;
      const quant = row.quantization && row.quantization !== "unknown" ? ` · ${row.quantization}` : "";
      opt.textContent = `${row.provider_name}${quant} · avg in ${money(row.blended_input)} · out ${money(row.output)}`;
      providerSelectChoice.append(opt);
    }
    const wanted = keep && providerRows.some((r) => r.tag === keep) ? keep : menu.choice || "";
    providerSelectChoice.value = providerRows.some((r) => r.tag === wanted) ? wanted : "";
    const now = menu.using_now ? `Last turn answered by ${menu.using_now}.` : "No turn answered yet.";
    providerStatus.textContent = `${menu.model}. ${now} Prices are USD per million tokens, cheapest first; "avg in" is the input price averaged with the cached price at ${menu.cache_percent}% cache.`;
    describeProvider(providerSelectChoice.value);
  }

  async function loadProviderMenu(cachePercent) {
    if (!providerSection) return;
    try {
      const menu = await getProviderMenu(cachePercent);
      if (menu.ok === false) {
        providerStatus.textContent = menu.message || "Provider list unavailable.";
        providerSelectChoice.replaceChildren();
        providerSaveBtn.disabled = true;
        return;
      }
      providerSaveBtn.disabled = false;
      if (cachePercent === undefined) cachePercentInput.value = String(menu.cache_percent);
      fillProviderMenu(menu);
    } catch (err) {
      providerStatus.textContent = String(err.message || err);
    }
  }

  cachePercentInput?.addEventListener("change", () => {
    void loadProviderMenu(Number(cachePercentInput.value || 0));
  });
  providerSelectChoice?.addEventListener("change", () => describeProvider(providerSelectChoice.value));
  providerSaveBtn?.addEventListener("click", async () => {
    setError("");
    try {
      const data = await putProviderChoice({
        tag: providerSelectChoice.value,
        cache_percent: Number(cachePercentInput.value || 0),
      });
      if (data.ok === false) {
        setError(data.message || "Failed to set the provider.");
        return;
      }
      showToastFn(data.message || "Provider set.");
      await loadProviderMenu(Number(cachePercentInput.value || 0));
    } catch (err) {
      setError(String(err.message || err));
    }
  });

  async function openSettings() {
    setError("");
    try {
      const [llm, hosting, undo] = await Promise.all([
        getLlmSettings(),
        getHostingSettings(),
        getUndoSettings(),
      ]);
      applyLlmToForm(llm);
      applyHostingToForm(hosting);
      applyUndoToForm(undo);
      if (apiKeyInput) apiKeyInput.value = "";
      backdrop.classList.remove("hidden");
      if (providerSection) providerSection.hidden = llm.provider !== "openrouter";
      if (llm.provider === "openrouter") void loadProviderMenu();
    } catch (err) {
      showToastFn(String(err.message || err), true);
    }
  }

  openBtn.addEventListener("click", () => {
    void openSettings();
  });

  closeBtn?.addEventListener("click", closeSettings);
  bindBackdropDismiss(backdrop, closeSettings);

  providerSelect?.addEventListener("change", () => {
    const nextProvider = providerSelect.value;
    const mapped = mapDeepSeekV4FlashModel(modelInput?.value, nextProvider);
    if (mapped && modelInput) {
      modelInput.value = mapped;
    }
    syncProviderHints(nextProvider, settingsDefaults);
  });

  llmSaveBtn?.addEventListener("click", async () => {
    setError("");
    try {
      const payload = {
        provider: providerSelect?.value || "openrouter",
        model: modelInput?.value?.trim() || "",
        max_input_tokens: Number(maxTokensInput?.value || 32768),
        input_warning_percent: Number(warningPercentInput?.value || 90),
        concurrent_llm_calls: concurrentLlmInput ? concurrentLlmInput.checked : true,
        force_json: forceJsonSelect?.value || "auto",
        reasoning: reasoningSelect?.value || "default",
      };
      const key = apiKeyInput?.value?.trim();
      if (key) payload.api_key = key;
      const data = await putLlmSettings(payload);
      if (data.ok === false) {
        setError(data.message || "Failed to apply settings.");
        return;
      }
      applyLlmToForm(data);
      if (apiKeyInput) apiKeyInput.value = "";
      if (providerSection) providerSection.hidden = data.provider !== "openrouter";
      if (data.provider === "openrouter") void loadProviderMenu(Number(cachePercentInput?.value || 80));
      showToastFn("LLM settings applied (this session only).");
      if (typeof onSettingsAppliedFn === "function") {
        await onSettingsAppliedFn(data);
      }
    } catch (err) {
      setError(String(err.message || err));
    }
  });

  hostingSaveBtn?.addEventListener("click", async () => {
    setError("");
    try {
      const data = await putHostingSettings({
        seat_ttl_hours: Number(seatTtlInput?.value ?? 3),
      });
      if (data.ok === false) {
        setError(data.message || "Failed to apply hosting settings.");
        return;
      }
      applyHostingToForm(data);
      const ttlNote =
        data.seat_ttl_hours === 0
          ? "Seats never expire (until restart)."
          : `New seats last ${data.seat_ttl_hours} hour${data.seat_ttl_hours === 1 ? "" : "s"}.`;
      showToastFn(`Seat lifetime updated (this session only). ${ttlNote}`);
    } catch (err) {
      setError(String(err.message || err));
    }
  });

  undoSaveBtn?.addEventListener("click", async () => {
    setError("");
    try {
      const data = await putUndoSettings({ undo_steps: Number(undoStepsInput?.value ?? 20) });
      if (data.ok === false) {
        setError(data.message || "Failed to apply undo settings.");
        return;
      }
      applyUndoToForm(data);
      const note =
        data.undo_steps === 0
          ? "Undo is off."
          : `Keeping the last ${data.undo_steps} turn${data.undo_steps === 1 ? "" : "s"}.`;
      showToastFn(`Undo updated (this session only). ${note}`);
    } catch (err) {
      setError(String(err.message || err));
    }
  });

  return {};
}
