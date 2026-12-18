"""Reads standards files and resolves what they extend."""
from __future__ import annotations

import pathlib
from collections.abc import Sequence
from functools import reduce

from pydantic import ValidationError

from ..errors import ConfigError
from .loader import first_error, read_layer
from .standards_set import StandardsSet


class StandardsLoader:
    def __init__(self, standards_dir: pathlib.Path) -> None:
        self._dir = standards_dir

    def available(self) -> list[str]:
        return sorted(path.stem for path in self._dir.glob("*.toml"))

    def load_all(self, names: Sequence[str]) -> StandardsSet:
        """Merge left to right, so a later standard overrides an earlier one, as in `extends`."""
        if not names:
            raise ConfigError("no standards named")
        return reduce(lambda base, top: top.merged_over(base), map(self.load, names))

    def load(self, name: str) -> StandardsSet:
        return self._resolve(name, ())

    def _resolve(self, name: str, chain: tuple[str, ...]) -> StandardsSet:
        if name in chain:
            raise ConfigError(f"standards cycle: {' -> '.join((*chain, name))}")
        path = self._dir / f"{name}.toml"
        if not path.is_file():
            raise ConfigError(f"unknown standard '{name}', expected {path} "
                              f"(available: {', '.join(self.available()) or 'none'})")
        data = read_layer(path)
        meta = data.pop("meta", {})
        if not isinstance(meta, dict):
            raise ConfigError(f"{path}: [meta] must be a table")
        try:
            standard = StandardsSet.model_validate({
                "name": data.pop("name", name), "extends": data.pop("extends", []),
                "description": meta.get("description", ""), "sections": data})
        except ValidationError as exc:
            raise ConfigError(f"{path}: {first_error(exc)}") from exc
        parents = [self._resolve(parent, (*chain, name)) for parent in standard.extends]
        return reduce(lambda base, top: top.merged_over(base), [*parents, standard])
