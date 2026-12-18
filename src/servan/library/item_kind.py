"""The two kinds of item the library holds."""
from __future__ import annotations

from enum import StrEnum


class ItemKind(StrEnum):
    AGENT = "agent"
    SKILL = "skill"
