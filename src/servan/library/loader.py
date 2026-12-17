"""Finds the reusable agents and skills in ~/.config/servan/library."""
from __future__ import annotations

import os
import pathlib

from ..config.loader import ConfigLoader
from ..errors import ConfigError


class LibraryLoader:
    def __init__(self, config_dir: pathlib.Path | None = None) -> None:
        override = os.environ.get("SERVAN_LIBRARY_DIR")
        self._dir = (pathlib.Path(override) if override
                     else ConfigLoader(config_dir).config_dir / "library")

    @property
    def library_dir(self) -> pathlib.Path:
        return self._dir

    def agents(self) -> dict[str, pathlib.Path]:
        return {path.stem: path for path in sorted((self._dir / "agents").glob("*.md"))}

    def skills(self) -> dict[str, pathlib.Path]:
        return {path.parent.name: path
                for path in sorted((self._dir / "skills").glob("*/SKILL.md"))}

    def agent_source(self, name: str) -> str:
        return self._find("agent", name, self.agents()).read_text(encoding="utf-8")

    def skill_source_dir(self, name: str) -> pathlib.Path:
        return self._find("skill", name, self.skills()).parent

    def _find(self, kind: str, name: str, items: dict[str, pathlib.Path]) -> pathlib.Path:
        if name not in items:
            raise ConfigError(f"unknown library {kind} '{name}', available: "
                              f"{', '.join(items) or 'none'} ({self._dir / f'{kind}s'})")
        return items[name]
