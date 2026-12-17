"""Token counts without a tokenizer."""
from __future__ import annotations

CHARS_PER_TOKEN = 3


def estimate_tokens(text: str) -> int:
    """On the high side: code averages more than three characters per token."""
    return len(text) // CHARS_PER_TOKEN + 1
