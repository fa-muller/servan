"""What a renderer is, and the artifacts it plans."""
from __future__ import annotations

import abc
import pathlib
import re
from collections.abc import Callable
from dataclasses import dataclass

from .. import frontmatter
from ..config.project_config import ProjectConfig
from ..errors import ConfigError
from ..files import write_text
from ..team.resolver import Team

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
    def plan(self, team: Team, project: ProjectConfig, root: pathlib.Path, *,
             force: bool = False) -> list[Artifact]:
        """`force` also replaces library installs that were edited locally."""


def text_artifact(path: pathlib.Path, content: str, summary: str) -> Artifact:
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return Artifact(path, summary)
    return Artifact(path, summary, lambda: write_text(path, content))


def with_model(text: str, qualified_id: str, source: str) -> tuple[str, str]:
    """The frontmatter with its `model:` line set or added, and the body after it."""
    try:
        document = frontmatter.split(text)
    except frontmatter.FrontmatterError as exc:
        raise ConfigError(f"{source}: invalid frontmatter: {exc}") from exc
    line, head = f"model: {qualified_id}", document.head
    if head is None:
        # OpenCode accepts a prompt without a head, but would run it with its default model.
        document, head = frontmatter.Document("", text), ""
    if _MODEL_LINE.search(head):
        head = _MODEL_LINE.sub(lambda _: line, head)
    else:
        head += f"{line}\n"
    return document.with_head(head), document.body
