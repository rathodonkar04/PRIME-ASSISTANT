"""Safe and predictable normalization for speech transcripts."""

from __future__ import annotations

import re
import unicodedata


_WHITESPACE = re.compile(r"\s+")
_NON_WORD = re.compile(r"[^\w\s]")


def normalize_command(command: str) -> str:
    """Normalize casing, punctuation and spacing without guessing intent."""

    if not isinstance(command, str):
        raise TypeError("Command must be a string.")

    text = unicodedata.normalize("NFKC", command).casefold()
    text = text.replace("’", "'")
    text = re.sub(r"\bdon't\b", "do not", text)
    text = re.sub(r"\bcan't\b", "cannot", text)
    text = _NON_WORD.sub(" ", text)
    return _WHITESPACE.sub(" ", text).strip()


def is_cancellation(command: str) -> bool:
    """Identify explicit negation before any side-effecting skill runs."""

    prefixes = (
        "do not ",
        "dont ",
        "never ",
        "cancel ",
        "stop ",
        "please do not ",
        "please dont ",
    )
    return command.startswith(prefixes)
