/** HTTP helpers for health, LLM, hosting and undo settings endpoints. */

export async function getHealth() {
  const res = await fetch("/api/health");
  if (!res.ok) {
    throw new Error(`GET /api/health failed: HTTP ${res.status}`);
  }
  return res.json();
}

let engineFeaturesPromise = null;

/** Newer-engine features ({ action_facts, inactive_agents }); fetched once. */
export function getEngineFeatures() {
  engineFeaturesPromise ??= getHealth()
    .then((health) => health.engine_features || {})
    .catch(() => ({}));
  return engineFeaturesPromise;
}

export async function getLlmSettings() {
  const res = await fetch("/api/settings/llm");
  if (!res.ok) {
    throw new Error(`GET /api/settings/llm failed: HTTP ${res.status}`);
  }
  return res.json();
}

export async function putLlmSettings({
  provider,
  api_key,
  model,
  max_input_tokens,
  input_warning_percent,
  concurrent_llm_calls,
  force_json,
  reasoning,
}) {
  const body = {};
  if (provider !== undefined) body.provider = provider;
  if (api_key !== undefined) body.api_key = api_key;
  if (model !== undefined) body.model = model;
  if (max_input_tokens !== undefined) body.max_input_tokens = max_input_tokens;
  if (input_warning_percent !== undefined) {
    body.input_warning_percent = input_warning_percent;
  }
  if (concurrent_llm_calls !== undefined) {
    body.concurrent_llm_calls = concurrent_llm_calls;
  }
  if (force_json !== undefined) {
    body.force_json = force_json;
  }
  if (reasoning !== undefined) {
    body.reasoning = reasoning;
  }
  const res = await fetch("/api/settings/llm", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || data.message || `HTTP ${res.status}`);
  }
  return data;
}

export async function getHostingSettings() {
  const res = await fetch("/api/settings/hosting");
  if (!res.ok) {
    throw new Error(`GET /api/settings/hosting failed: HTTP ${res.status}`);
  }
  return res.json();
}

export async function putHostingSettings({ public_base_url, seat_ttl_hours } = {}) {
  const body = {};
  if (public_base_url !== undefined) {
    body.public_base_url = public_base_url;
  }
  if (seat_ttl_hours !== undefined && seat_ttl_hours !== null) {
    body.seat_ttl_hours = Number(seat_ttl_hours);
  }
  const res = await fetch("/api/settings/hosting", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || data.message || `HTTP ${res.status}`);
  }
  return data;
}

export async function getUndoSettings() {
  const res = await fetch("/api/settings/undo");
  if (!res.ok) {
    throw new Error(`GET /api/settings/undo failed: HTTP ${res.status}`);
  }
  return res.json();
}

export async function putUndoSettings({ undo_steps }) {
  const res = await fetch("/api/settings/undo", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ undo_steps: Number(undo_steps) }),
  });
  const data = await res.json();
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? data.detail[0]?.msg : data.detail;
    throw new Error(detail || data.message || `HTTP ${res.status}`);
  }
  return data;
}

/** OpenRouter providers for the model, cheapest first at cachePercent. */
export async function getProviderMenu(cachePercent) {
  const query = cachePercent === undefined ? "" : `?cache_percent=${Number(cachePercent)}`;
  const res = await fetch(`/api/settings/provider${query}`);
  if (!res.ok) {
    throw new Error(`GET /api/settings/provider failed: HTTP ${res.status}`);
  }
  return res.json();
}

/** Pick a provider for the model ("" = let OpenRouter choose). */
export async function putProviderChoice({ tag, cache_percent }) {
  const res = await fetch("/api/settings/provider", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tag: tag || "", cache_percent }),
  });
  if (!res.ok) {
    throw new Error(`PUT /api/settings/provider failed: HTTP ${res.status}`);
  }
  return res.json();
}
