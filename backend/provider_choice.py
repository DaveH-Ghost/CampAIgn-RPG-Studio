"""Which OpenRouter provider serves the model (Dave, Jan 1 2027).

The GM Settings "Provider" menu lists every provider OpenRouter offers for the
model in ``.env``, sorted by OpenRouter's per-token prices: the input price
mixed with the cache-read price at the GM's cache %, then the output price.
The cache % only re-sorts the list; nothing changes until the GM picks a
provider. The pick is saved per model in ``provider_choices.json`` (Studio
folder, not in git): a model with no pick lets OpenRouter choose (sticky
routing). A pick only puts that provider first; fallbacks stay on, so an
outage never stops the game.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from campaign_rpg_engine.llm.client import (
    PROVIDER_OPENROUTER,
    blended_input_price,
    get_llm_provider,
    last_llm_provider,
    list_openrouter_endpoints,
    resolve_llm_model,
    set_openrouter_provider_order,
)

_STUDIO_DIR = Path(__file__).resolve().parent.parent
CHOICES_ENV = "STUDIO_PROVIDER_CHOICES_FILE"
DEFAULT_CACHE_PERCENT = 80


def _path() -> Path:
    return Path(os.getenv(CHOICES_ENV) or (_STUDIO_DIR / "provider_choices.json"))


def _load() -> dict[str, Any]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict[str, Any]) -> None:
    _path().write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _model() -> str:
    try:
        return resolve_llm_model()
    except RuntimeError:
        return ""


def saved_choice(model: str | None = None) -> str:
    """The provider tag picked for *model* ("" = let OpenRouter choose)."""
    choices = _load().get("choices") or {}
    return str(choices.get(model or _model(), "") or "")


def apply_saved_choice() -> None:
    """Use the saved pick for the current model (startup, model change)."""
    tag = saved_choice()
    set_openrouter_provider_order([tag] if tag else None)


def provider_menu(cache_percent: int | None = None) -> dict[str, Any]:
    if get_llm_provider() != PROVIDER_OPENROUTER:
        return {"ok": False, "message": "Provider choice is for OpenRouter only."}
    data = _load()
    if cache_percent is None:
        cache_percent = int(data.get("cache_percent", DEFAULT_CACHE_PERCENT))
    cache_percent = max(0, min(100, int(cache_percent)))
    model = _model()
    try:
        rows = list_openrouter_endpoints(model)
    except Exception as exc:  # network, bad model id
        return {"ok": False, "message": f"Couldn't fetch the provider list: {exc}"}
    for row in rows:
        row["blended_input"] = blended_input_price(row, cache_percent / 100)
    rows.sort(
        key=lambda r: (
            r["blended_input"] is None,
            r["blended_input"] or 0,
            r["output"] if r["output"] is not None else float("inf"),
        )
    )
    return {
        "ok": True,
        "model": model,
        "using_now": last_llm_provider(),
        "choice": saved_choice(model),
        "cache_percent": cache_percent,
        "providers": rows,
    }


def set_provider_choice(tag: str, cache_percent: int | None = None) -> dict[str, Any]:
    """Pick a provider for the current model ("" = let OpenRouter choose)."""
    if get_llm_provider() != PROVIDER_OPENROUTER:
        return {"ok": False, "message": "Provider choice is for OpenRouter only."}
    data = _load()
    choices = dict(data.get("choices") or {})
    model = _model()
    tag = (tag or "").strip()
    if tag:
        choices[model] = tag
    else:
        choices.pop(model, None)
    data["choices"] = choices
    if cache_percent is not None:
        data["cache_percent"] = max(0, min(100, int(cache_percent)))
    _save(data)
    apply_saved_choice()
    who = tag or "OpenRouter's choice"
    return {"ok": True, "message": f"Provider for {model}: {who}.", "choice": tag}
