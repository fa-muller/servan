"""Chooses what a model gets to see, so that a request always fits its window.

Nothing is carried over from earlier requests. The state of the work is in the files and in the
output of the check, and both are read again every time.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..abstractions import ProcessRunner
from ..files import project_files, read_source
from .outline import outline
from .relevance import rank
from .tokens import estimate_tokens

MAX_FILE_CHARS = 200_000
LISTED_FILES = 60
_NOISE = re.compile(r"(^|/)(\.(?!github)[^/]+(/|$)|[^/]*\.lock$|package-lock\.json$|wiki/|raw/)")
_WORD = re.compile(r"[A-Za-z_]\w{2,}")


@dataclass(frozen=True, slots=True)
class ContextFile:
    path: str
    text: str
    editable: bool
    complete: bool


@dataclass(frozen=True, slots=True)
class ContextPack:
    files: tuple[ContextFile, ...]
    others: tuple[str, ...]

    @property
    def editable(self) -> tuple[ContextFile, ...]:
        return tuple(file for file in self.files if file.editable)


class ContextBuilder:
    def __init__(self, runner: ProcessRunner) -> None:
        self._runner = runner

    def build(self, root: Path, task: str, failure: str, touched: tuple[str, ...],
              may_write: Callable[[str], bool], budget: int) -> ContextPack:
        """The most relevant files within `budget` tokens, shortened where they do not fit."""
        sources = self._sources(root)
        names = frozenset(_WORD.findall(f"{task}\n{failure}"))
        chosen: list[ContextFile] = []
        others: list[str] = []
        for rel in rank(sources, task, failure, touched):
            file = _fit(rel, sources[rel], may_write(rel), names, budget)
            if file is None:
                others.append(rel)
                continue
            budget -= estimate_tokens(file.text) + estimate_tokens(rel) + 10
            chosen.append(file)
        return ContextPack(tuple(chosen), tuple(others[:LISTED_FILES]))

    def _sources(self, root: Path) -> dict[str, str]:
        found = {}
        for rel in project_files(root, self._runner):
            if not _NOISE.search(rel):
                text = read_source(root / rel)
                if text is not None and len(text) <= MAX_FILE_CHARS:
                    found[rel] = text
        return found


def _fit(rel: str, text: str, editable: bool, names: frozenset[str],
         budget: int) -> ContextFile | None:
    if estimate_tokens(text) <= budget:
        return ContextFile(rel, text, editable, complete=True)
    for keep in (names, frozenset[str]()):
        short = outline(rel, text, keep)
        if short and estimate_tokens(short) <= budget:
            return ContextFile(rel, short, editable, complete=False)
    return None
