"""In-memory LLM settings for campaign-rpg-studio (1.7.7)."""

from __future__ import annotations

import os
from typing import Any

from campaign_rpg_engine import (
    DEFAULT_INPUT_WARNING_PERCENT,
    DEFAULT_MAX_INPUT_TOKENS,
    concurrent_llm_calls_enabled,
    get_input_warning_percent,
    get_llm_force_json_setting,
    get_llm_provider,
    get_llm_reasoning,
    get_max_input_tokens,
    set_concurrent_llm_calls,
    set_llm_force_json,
    set_llm_reasoning,
)
from campaign_rpg_engine.llm.client import (
    DEFAULT_FEATHERLESS_MODEL,
    DEFAULT_OPENROUTER_MODEL,
    FORCE_JSON_MODES,
    PROVIDER_FEATHERLESS,
    PROVIDER_LOCAL,
    PROVIDER_OPENROUTER,
    REASONING_MODES,
    normalize_llm_force_json,
    normalize_llm_reasoning,
    resolve_llm_model,
)

VALID_PROVIDERS = frozenset({PROVIDER_OPENROUTER, PROVIDER_FEATHERLESS, PROVIDER_LOCAL})

_KEY_ENV_BY_PROVIDER = {
    PROVIDER_OPENROUTER: "OPENROUTER_API_KEY",
    PROVIDER_FEATHERLESS: "FEATHERLESS_API_KEY",
    PROVIDER_LOCAL: "LOCAL_LLM_API_KEY",
}
_MODEL_ENV_BY_PROVIDER = {
    PROVIDER_OPENROUTER: "OPENROUTER_MODEL",
    PROVIDER_FEATHERLESS: "FEATHERLESS_MODEL",
    PROVIDER_LOCAL: "LOCAL_LLM_MODEL",
}


def get_llm_settings() -> dict[str, Any]:
    provider = get_llm_provider()
    key = os.environ.get(_KEY_ENV_BY_PROVIDER[provider], "").strip()
    try:
        model = resolve_llm_model()
    except RuntimeError:
        # Local provider with no LOCAL_LLM_MODEL yet: still let Settings open.
        model = ""
    return {
        "ok": True,
        "provider": provider,
        "model": model,
        # The local provider works without a key (Ollama ignores it).
        "key_configured": bool(key) or provider == PROVIDER_LOCAL,
        "max_input_tokens": get_max_input_tokens(),
        "input_warning_percent": get_input_warning_percent(),
        "concurrent_llm_calls": concurrent_llm_calls_enabled(),
        "force_json": get_llm_force_json_setting(),
        "force_json_modes": list(FORCE_JSON_MODES),
        "reasoning": get_llm_reasoning(),
        "reasoning_modes": list(REASONING_MODES),
        "defaults": {
            "openrouter_model": DEFAULT_OPENROUTER_MODEL,
            "featherless_model": DEFAULT_FEATHERLESS_MODEL,
            "max_input_tokens": DEFAULT_MAX_INPUT_TOKENS,
            "input_warning_percent": DEFAULT_INPUT_WARNING_PERCENT,
            "concurrent_llm_calls": True,
            "force_json": "auto",
            "reasoning": "default",
        },
    }


def put_llm_settings(
    *,
    provider: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    max_input_tokens: int | None = None,
    input_warning_percent: int | None = None,
    concurrent_llm_calls: bool | None = None,
    force_json: str | None = None,
    reasoning: str | None = None,
) -> dict[str, Any]:
    if provider is not None:
        cleaned = provider.strip().lower()
        if cleaned not in VALID_PROVIDERS:
            return {
                "ok": False,
                "message": f"provider must be openrouter, featherless or local (got {provider!r}).",
            }
        os.environ["LLM_PROVIDER"] = cleaned

    active = get_llm_provider()
    key_env = _KEY_ENV_BY_PROVIDER[active]
    model_env = _MODEL_ENV_BY_PROVIDER[active]

    if api_key is not None:
        cleaned = api_key.strip()
        if cleaned:
            os.environ[key_env] = cleaned
        elif key_env in os.environ:
            del os.environ[key_env]

    if model is not None:
        cleaned_model = model.strip()
        if cleaned_model:
            os.environ[model_env] = cleaned_model
        elif model_env in os.environ:
            del os.environ[model_env]
        from backend.provider_choice import apply_saved_choice

        apply_saved_choice()  # the provider picked for this model, if any

    if max_input_tokens is not None:
        if int(max_input_tokens) < 1:
            return {"ok": False, "message": "max_input_tokens must be at least 1."}
        os.environ["LLM_MAX_INPUT_TOKENS"] = str(int(max_input_tokens))

    if input_warning_percent is not None:
        pct = int(input_warning_percent)
        if pct < 1 or pct > 100:
            return {
                "ok": False,
                "message": "input_warning_percent must be between 1 and 100.",
            }
        os.environ["LLM_INPUT_WARNING_PERCENT"] = str(pct)

    if concurrent_llm_calls is not None:
        set_concurrent_llm_calls(bool(concurrent_llm_calls))

    if force_json is not None:
        if normalize_llm_force_json(force_json) is None:
            return {
                "ok": False,
                "message": (
                    "force_json must be auto, off, json, json_schema or json_schema_static "
                    f"(got {force_json!r})."
                ),
            }
        set_llm_force_json(force_json)

    if reasoning is not None:
        if normalize_llm_reasoning(reasoning) is None:
            return {
                "ok": False,
                "message": (
                    "reasoning must be default, off, low, medium, high or xhigh "
                    f"(got {reasoning!r})."
                ),
            }
        set_llm_reasoning(reasoning)

    return get_llm_settings()
