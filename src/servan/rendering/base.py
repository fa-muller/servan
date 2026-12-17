"""What a renderer is, and the artifacts it plans."""
from __future__ import annotations

import abc
import pathlib
import re
from collections.abc import Callable
from dataclasses import dataclass

from ..config.global_config import GlobalConfig
from ..config.project_config import ProjectConfig
from ..files import write_text
from ..team.resolver import Team

_FRONTMATTER = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)
_MODEL_LINE = re.compile(r"(?m)^model:.*$")


@dataclass(frozen=True, slots=True)
class Artifact:
    """A file or folder `sync` manages. `write` is None when it is already up to date."""
    path: pathlib.Path
    summary: str
    write: Callable[[], None] | None = None

    @property
    def changed(self) -> bool:
        return self.write is not None


class Renderer(abc.ABC):
    """Projects the configuration into files for one consumer.

    Rendering only plans. SyncService writes once every renderer has succeeded, so a
    configuration error in one of them never leaves a project half updated.
    """

    @abc.abstractmethod
    def plan(self, team: Team, config: GlobalConfig, project: ProjectConfig,
             root: pathlib.Path, *, force: bool = False) -> list[Artifact]:
        """`force` also replaces library installs that were edited locally."""


def text_artifact(path: pathlib.Path, content: str, summary: str) -> Artifact:
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return Artifact(path, summary)
    return Artifact(path, summary, lambda: write_text(path, content))


def split_frontmatter(text: str) -> tuple[str, str]:
    match = _FRONTMATTER.match(text)
    return (text[:match.end()], text[match.end():]) if match else ("", text)


def set_model(frontmatter: str, qualified_id: str) -> str:
    return _MODEL_LINE.sub(lambda _: f"model: {qualified_id}", frontmatter)


def has_model(frontmatter: str) -> bool:
    return _MODEL_LINE.search(frontmatter) is not None
