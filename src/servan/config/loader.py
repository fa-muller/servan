"""Reads the layered TOML configuration."""
from __future__ import annotations

import os
import pathlib
import tomllib
from typing import Any

from pydantic import ValidationError

from ..errors import ConfigError
from ..logging_setup import get_logger
from .global_config import GlobalConfig
from .project_config import ProjectConfig

_log = get_logger("config.loader")

SCHEMA_VERSION = 1
REQUIRED_LAYERS = ("providers", "models", "profiles")
OPTIONAL_LAYERS = ("prices",)


class ConfigLoader:
    """Reads ~/.config/servan (or $SERVAN_CONFIG_DIR) and a project's .servan.toml."""

    def __init__(self, config_dir: pathlib.Path | None = None) -> None:
        self._dir = config_dir or pathlib.Path(
            os.environ.get("SERVAN_CONFIG_DIR", pathlib.Path.home() / ".config/servan")
        )

    @property
    def config_dir(self) -> pathlib.Path:
        return self._dir

    @property
    def standards_dir(self) -> pathlib.Path:
        return self._dir / "standards"

    def load_global(self) -> GlobalConfig:
        merged: dict[str, Any] = {}
        for layer in (*REQUIRED_LAYERS, *OPTIONAL_LAYERS):
            path = self._dir / f"{layer}.toml"
            if layer in REQUIRED_LAYERS or path.exists():
                merged.update(read_layer(path))
        merged.pop("currency", None)  # a note for the reader of prices.toml
        try:
            config = GlobalConfig.model_validate(merged)
        except ValidationError as exc:
            raise ConfigError(f"{self._dir}: {first_error(exc)}") from exc
        config.cross_validate()
        _log.info("loaded %s (%d models, %d profiles)",
                  self._dir, len(config.models), len(config.profiles))
        return config

    def load_project(self, root: pathlib.Path) -> ProjectConfig:
        path = root / ".servan.toml"
        if not path.exists():
            _log.info("no .servan.toml in %s, using defaults", root)
            return ProjectConfig()
        try:
            return ProjectConfig.model_validate(_read_toml(path))
        except ValidationError as exc:
            raise ConfigError(f"{path}: {first_error(exc)}") from exc


def read_layer(path: pathlib.Path) -> dict[str, Any]:
    data = _read_toml(path)
    version = data.pop("schema", None)
    # By type as well, because TOML's `true` equals 1 in Python.
    if type(version) is not int or version != SCHEMA_VERSION:
        raise ConfigError(f"{path}: expected `schema = {SCHEMA_VERSION}`, found {version!r}")
    return data


def first_error(exc: ValidationError) -> str:
    error = exc.errors()[0]
    location = ".".join(str(part) for part in error["loc"])
    return f"invalid value at '{location}': {error['msg']}"


def read_utf8(path: pathlib.Path) -> str:
    """The text as it is on disk. Editors on Windows like to save as UTF-16 or with a mark."""
    try:
        text = path.read_bytes().decode()
    except UnicodeDecodeError:
        text = None
    if text is None or text.startswith("\ufeff"):
        raise ConfigError(f"{path} is not plain UTF-8; save it as UTF-8 without a byte order mark")
    return text


def _read_toml(path: pathlib.Path) -> dict[str, Any]:
    try:
        return tomllib.loads(read_utf8(path))
    except FileNotFoundError as exc:
        raise ConfigError(f"missing {path}; copy a starting point from examples/config") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {path}: {exc}") from exc
