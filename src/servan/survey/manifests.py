"""Reads dependencies and entry points out of package manifests."""
from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

_NAME_END = re.compile(r"[<>=!~;\[ ]")
_GO_REQUIRE = re.compile(r"^\s*(?:require\s+)?(\S+)\s+v\S+")


@dataclass(frozen=True, slots=True)
class Manifest:
    dependencies: list[str]
    entry_points: list[str]


def parse_manifest(name: str, text: str) -> Manifest:
    """Raise ValueError when the manifest is malformed."""
    try:
        return PARSERS[name](text)
    except (AttributeError, TypeError) as exc:
        raise ValueError(f"unexpected structure: {exc}") from exc


def _pyproject(text: str) -> Manifest:
    project = tomllib.loads(text).get("project", {})
    scripts = sorted(project.get("scripts", {}))
    return Manifest(_requirement_names(project.get("dependencies", [])),
                    [f"{script} [project.scripts]" for script in scripts])


def _package_json(text: str) -> Manifest:
    data: dict[str, Any] = json.loads(text)
    entries = [f"{data['main']} main"] if data.get("main") else []
    commands = data.get("bin") or []
    entries += [f"{command} bin"
                for command in ([commands] if isinstance(commands, str) else sorted(commands))]
    return Manifest(sorted({*data.get("dependencies", {}), *data.get("devDependencies", {})}),
                    entries)


def _requirements(text: str) -> Manifest:
    lines = (line.strip() for line in text.splitlines())
    return Manifest(_requirement_names(line for line in lines
                                       if not line.startswith(("#", "-"))), [])


def _cargo(text: str) -> Manifest:
    return Manifest(sorted(tomllib.loads(text).get("dependencies", {})), [])


def _go_mod(text: str) -> Manifest:
    matches = (_GO_REQUIRE.match(line) for line in text.splitlines())
    return Manifest(sorted({match.group(1) for match in matches if match}), [])


def _requirement_names(requirements: Iterable[str]) -> list[str]:
    return sorted({_NAME_END.split(line.strip())[0] for line in requirements} - {""})


PARSERS: dict[str, Callable[[str], Manifest]] = {
    "pyproject.toml": _pyproject,
    "package.json": _package_json,
    "requirements.txt": _requirements,
    "Cargo.toml": _cargo,
    "go.mod": _go_mod,
}
