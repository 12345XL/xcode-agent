from __future__ import annotations

import json
import math
import unicodedata
from collections.abc import Iterable
from typing import Any


def estimate_text_tokens(text: str) -> int:
    """Return a conservative tokenizer-independent token estimate.

    OpenAI-compatible providers do not expose one shared tokenizer.  Counting
    CJK and other non-ASCII characters separately avoids the large
    under-estimate produced by the common ``len(text) / 4`` shortcut.
    """

    if not text:
        return 0
    ascii_chars = 0
    cjk_chars = 0
    other_unicode = 0
    for char in text:
        codepoint = ord(char)
        if codepoint < 128:
            ascii_chars += 1
        elif _is_cjk(codepoint):
            cjk_chars += 1
        else:
            other_unicode += 1
    return max(1, math.ceil(ascii_chars / 4) + cjk_chars + math.ceil(other_unicode * 1.5))


def estimate_json_tokens(value: Any) -> int:
    return estimate_text_tokens(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def estimate_message_tokens(messages: Iterable[Any]) -> int:
    total = 0
    for message in messages:
        if hasattr(message, "to_dict"):
            value = message.to_dict()
        else:
            value = message
        total += estimate_json_tokens(value) + 4
    return total


def truncate_text_to_tokens(text: str, max_tokens: int, *, suffix: str = "\n...[trimmed]") -> str:
    if max_tokens <= 0:
        return ""
    if estimate_text_tokens(text) <= max_tokens:
        return text
    suffix_tokens = estimate_text_tokens(suffix)
    target = max(0, max_tokens - suffix_tokens)
    low = 0
    high = len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if estimate_text_tokens(text[:middle]) <= target:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + suffix


def _is_cjk(codepoint: int) -> bool:
    return (
        0x3400 <= codepoint <= 0x4DBF
        or 0x4E00 <= codepoint <= 0x9FFF
        or 0xF900 <= codepoint <= 0xFAFF
        or 0x20000 <= codepoint <= 0x3134F
        or "CJK" in unicodedata.name(chr(codepoint), "")
    )


__all__ = [
    "estimate_json_tokens",
    "estimate_message_tokens",
    "estimate_text_tokens",
    "truncate_text_to_tokens",
]
