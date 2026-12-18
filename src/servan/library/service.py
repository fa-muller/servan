"""Adds, removes and creates library items."""
from __future__ import annotations

import json
import pathlib
import re
import shutil
import tomllib

from ..errors import ConfigError
from ..files import read_utf8, write_text
from ..logging_setup import get_logger
from .item_kind import ItemKind
from .layout import agent_file, skill_dir
from .loader import LibraryLoader
from .lockfile import LibraryLock, content_hash, folder_hash

_log = get_logger("library.service")

_TEAM_SECTION = re.compile(r"(?ms)^\[team\].*?(?=^\[|\Z)")

AGENT_SKELETON = """\
---
description: TODO, one line on what this role does and what it must not do
mode: subagent
model: ollama/CHANGE-ME
---
You are {name}. State your inputs, your outputs, and your hard limits.
"""

SKILL_SKELETON = """\
---
name: {name}
description: TODO, what this skill helps with and when to use it
---
# {name}

Instructions, examples, and references for the agent.
"""


def _set_team_list(text: str, key: str, values: list[str]) -> str:
    rendered = f"{key} = [{', '.join(json.dumps(v) for v in values)}]"
    if text and not text.endswith("\n"):
        text += "\n"
    section = _TEAM_SECTION.search(text)
    if section is None:
        return f"{text}\n[team]\n{rendered}\n" if text else f"[team]\n{rendered}\n"
    body = section.group(0)
    line = re.search(rf"(?ms)^{key}\s*=\s*\[[^\]]*\]", body)
    if line:
        body = body[:line.start()] + rendered + body[line.end():]
    else:
        header_end = body.index("\n") + 1
        body = body[:header_end] + rendered + "\n" + body[header_end:]
    return text[:section.start()] + body + text[section.end():]


def _team_values(path: pathlib.Path, text: str, key: str) -> list[str]:
    try:
        team = tomllib.loads(text).get("team", {})
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {path}: {exc}") from exc
    values = team.get(key, []) if isinstance(team, dict) else None
    if not isinstance(values, list):
        raise ConfigError(f"{path}: [team] {key} has to be a list of names")
    return [str(value) for value in values]


def _write_team_list(path: pathlib.Path, text: str, key: str, values: list[str]) -> None:
    """The edit works on the text to keep comments, so it is checked before it is written."""
    updated = _set_team_list(text, key, values)
    try:
        written = tomllib.loads(updated).get("team", {}).get(key)
    except (tomllib.TOMLDecodeError, AttributeError):
        written = None
    if written != values:
        raise ConfigError(f"servan cannot edit [team] the way {path} is written; set "
                          f"{key} = {json.dumps(values)} in a plain [team] table yourself")
    write_text(path, updated)


def _read(path: pathlib.Path) -> str:
    return read_utf8(path).replace("\r\n", "\n") if path.exists() else ""


def _single_name(name: str, kind: ItemKind) -> str:
    """Names become file and folder names, so `../x` would leave the library."""
    if name in ("", ".", "..") or {"/", "\\"} & set(name) or name != pathlib.PurePath(name).name:
        raise ConfigError(f"'{name}' cannot be the name of a library {kind}; use one word "
                          "without slashes")
    return name


class LibraryService:
    def __init__(self, loader: LibraryLoader) -> None:
        self._loader = loader

    def add(self, root: pathlib.Path, name: str) -> str:
        if name in self._loader.agents():
            key, hint = "extra_agents", f' once it has a model: [roles] {name} = "<alias>"'
        elif name in self._loader.skills():
            key, hint = "skills", ""
        else:
            raise ConfigError(f"unknown library item '{name}', "
                              f"agents: {', '.join(self._loader.agents()) or 'none'}; "
                              f"skills: {', '.join(self._loader.skills()) or 'none'}")
        path = root / ".servan.toml"
        text = _read(path)
        values = _team_values(path, text, key)
        if name in values:
            return f"library item {name} already in [team] {key}"
        _write_team_list(path, text, key, sorted([*values, name]))
        _log.info("added library item '%s' to [team] %s in %s", name, key, path)
        return f"added {name} to [team] {key}; `servan sync` installs it{hint}"

    def remove(self, root: pathlib.Path, name: str) -> str:
        path = root / ".servan.toml"
        text = _read(path)
        key = next((k for k in ("extra_agents", "skills")
                    if name in _team_values(path, text, k)), None)
        if key is None:
            raise ConfigError(f"library item '{name}' is not in [team] extra_agents or skills")
        remaining = [value for value in _team_values(path, text, key) if value != name]
        _write_team_list(path, text, key, remaining)
        kind = ItemKind.AGENT if key == "extra_agents" else ItemKind.SKILL
        note = self._uninstall(root, name, kind)
        _log.info("removed library item '%s' from %s (%s)", name, path, note)
        return f"removed {name} from [team] {key}; {note}"

    def new_agent(self, name: str) -> pathlib.Path:
        path = self._loader.library_dir / "agents" / f"{_single_name(name, ItemKind.AGENT)}.md"
        if path.exists():
            raise ConfigError(f"library agent '{name}' already exists: {path}")
        write_text(path, AGENT_SKELETON.format(name=name))
        _log.info("scaffolded library agent %s", path)
        return path

    def new_skill(self, name: str) -> pathlib.Path:
        folder = self._loader.library_dir / "skills" / _single_name(name, ItemKind.SKILL)
        path = folder / "SKILL.md"
        if path.exists():
            raise ConfigError(f"library skill '{name}' already exists: {folder}")
        write_text(path, SKILL_SKELETON.format(name=name))
        _log.info("scaffolded library skill %s", folder)
        return path

    def import_claude(self, source: pathlib.Path) -> pathlib.Path:
        source = source.resolve()  # `.` has no name of its own
        if not (source / "SKILL.md").is_file():
            raise ConfigError(f"no SKILL.md in {source}, so it is not a skill folder")
        target = self._loader.library_dir / "skills" / _single_name(source.name, ItemKind.SKILL)
        if target.exists():
            raise ConfigError(
                f"skill '{source.name}' already exists in the library: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target)
        _log.info("imported Claude skill %s -> %s", source, target)
        return target

    @staticmethod
    def _uninstall(root: pathlib.Path, name: str, kind: ItemKind) -> str:
        lock = LibraryLock.load(root)
        entry = lock.installs.pop(f"{kind}:{name}", None)
        if entry is None:
            return "no managed install found"
        installed = agent_file(root, name) if kind is ItemKind.AGENT else skill_dir(root, name)
        where = installed.parent.relative_to(root).as_posix()
        note = "install already gone"
        if kind is ItemKind.AGENT and installed.is_file():
            if content_hash(installed.read_text(encoding="utf-8")) == entry.sha256:
                installed.unlink()
                note = f"deleted {where} install"
            else:
                note = f"kept locally modified {where} copy"
        elif kind is ItemKind.SKILL and installed.is_dir():
            if folder_hash(installed) == entry.sha256:
                shutil.rmtree(installed)
                note = f"deleted {where} install"
            else:
                note = f"kept locally modified {where} copy"
        lock.save(root)
        return note
