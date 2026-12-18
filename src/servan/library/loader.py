"""Finds the reusable agents and skills in the library folder."""
from __future__ import annotations

import pathlib

from ..errors import ConfigError
from .item_kind import ItemKind


class LibraryLoader:
    """Reads the library folder, which holds `agents/` and `skills/`."""

    def __init__(self, library_dir: pathlib.Path) -> None:
        self._dir = library_dir

    @property
    def library_dir(self) -> pathlib.Path:
        return self._dir

    def agents(self) -> dict[str, pathlib.Path]:
        return {path.stem: path for path in sorted((self._dir / "agents").glob("*.md"))}

    def skills(self) -> dict[str, pathlib.Path]:
        return {path.parent.name: path
                for path in sorted((self._dir / "skills").glob("*/SKILL.md"))}

    def agent_source(self, name: str) -> str:
        return self._find(ItemKind.AGENT, name, self.agents()).read_text(encoding="utf-8")

    def skill_source_dir(self, name: str) -> pathlib.Path:
        return self._find(ItemKind.SKILL, name, self.skills()).parent

    def _find(self, kind: ItemKind, name: str, items: dict[str, pathlib.Path]) -> pathlib.Path:
        if name not in items:
            raise ConfigError(f"unknown library {kind} '{name}', available: "
                              f"{', '.join(items) or 'none'} ({self._dir / f'{kind}s'})")
        return items[name]
