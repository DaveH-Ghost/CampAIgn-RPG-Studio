"""Which OpenRouter provider serves the model (Dave, Jan 1 2027).

The GM Settings "Provider" menu lists every provider OpenRouter offers for the
model in ``.env``, sorted by OpenRouter's per-token prices: the input price
mixed with the cache-read price at the GM's cache %, then the output price.
The cache % only re-sorts the list; nothing changes until the GM picks a
provider. The pick is saved per model in ``provider_choices.json`` (Studio
folder, not in git): a model with no pick lets OpenRouter choose (sticky
routing). A pick only puts that provider first; fallbacks stay on, so an
outage never stops the game.

Backups (Jan 2 2027): the next BACKUP_COUNT providers on the list, at the
cache % used for the pick, go right after it. The cheapest provider is often
rate-limited; without backups OpenRouter fell back to whoever it liked (a
Midway run picked for $0.03 input went 164 of 168 turns to a $0.10 provider).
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
DEFAULT_CACHE_PERCENT = 40
"""Story turns cached 42% of prompt tokens in a live Midway run (Jan 2 2027)."""
BACKUP_COUNT = 2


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


def saved_backups(model: str | None = None) -> list[str]:
    """The backups saved with *model*'s pick, in order."""
    backups = _load().get("backups") or {}
    return [str(t) for t in backups.get(model or _model(), []) if str(t).strip()]


def apply_saved_choice() -> None:
    """Use the saved pick and its backups for the current model (startup, model change)."""
    tag = saved_choice()
    set_openrouter_provider_order([tag, *saved_backups()] if tag else None)


def _backups_for(tag: str, cache_percent: int) -> list[str]:
    """The next BACKUP_COUNT providers after *tag* on the price list ([] if the list fails)."""
    menu = provider_menu(cache_percent)
    tags = [str(r["tag"]) for r in menu.get("providers") or []]
    if tag not in tags:
        return []
    return tags[tags.index(tag) + 1 : tags.index(tag) + 1 + BACKUP_COUNT]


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
        "backups": saved_backups(model),
        "cache_percent": cache_percent,
        "providers": rows,
    }


def set_provider_choice(tag: str, cache_percent: int | None = None) -> dict[str, Any]:
    """Pick a provider for the current model ("" = let OpenRouter choose)."""
    if get_llm_provider() != PROVIDER_OPENROUTER:
        return {"ok": False, "message": "Provider choice is for OpenRouter only."}
    data = _load()
    if cache_percent is not None:
        data["cache_percent"] = max(0, min(100, int(cache_percent)))
    percent = int(data.get("cache_percent", DEFAULT_CACHE_PERCENT))
    choices = dict(data.get("choices") or {})
    backups = dict(data.get("backups") or {})
    model = _model()
    tag = (tag or "").strip()
    if tag:
        choices[model] = tag
        backups[model] = _backups_for(tag, percent)
    else:
        choices.pop(model, None)
        backups.pop(model, None)
    data["choices"] = choices
    data["backups"] = backups
    _save(data)
    apply_saved_choice()
    who = tag or "OpenRouter's choice"
    if backups.get(model):
        who += f" (then {', '.join(backups[model])})"
    return {
        "ok": True,
        "message": f"Provider for {model}: {who}.",
        "choice": tag,
        "backups": backups.get(model, []),
    }
