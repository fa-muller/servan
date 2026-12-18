"""An edit that replaces the whole file."""
from __future__ import annotations

from dataclasses import dataclass

from .edit import Edit


@dataclass(frozen=True, slots=True)
class Rewrite(Edit):
    path: str
    content: str

    def apply(self, current: str | None) -> str:
        return self.content.rstrip("\n") + "\n"
