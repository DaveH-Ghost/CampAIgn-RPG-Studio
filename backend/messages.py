"""Tidy engine messages for Studio's toasts."""

from __future__ import annotations

import re

_CLI_ID_HINT = re.compile(
    r"\s*Use '(?:agents|objects)' or 'list' to (?:look up|see all)(?: \w+)? ids\."
)
_MEMORY_TAG = re.compile(r"\s+memory=\S+")


def strip_cli_hints(message: str) -> str:
    """
    Drop text-console details from engine messages: "Use 'objects' or 'list'…"
    tips and the "memory=recent_turns" tag. Studio has a map and dialogs instead.
    """
    text = _CLI_ID_HINT.sub("", message or "")
    return _MEMORY_TAG.sub("", text).strip()
