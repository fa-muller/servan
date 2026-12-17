"""Reads file changes out of a model's plain text answer and applies them."""
from __future__ import annotations

import abc
import ast
import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass

from ..context import ContextFile, definitions

_HEAD = r"^[#*\s]*{}:?[*\s]*`?([^\s`*]+)`?[*\s]*?\n+"
_REWRITE = re.compile(r"(?ms)" + _HEAD.format("FILE") + r"(`{3,})[^\n]*\n(.*?)\n?^\2\s*$")
_PATCH = re.compile(r"(?ms)" + _HEAD.format("EDIT") + r"(.*?)(?=^[#*\s]*(?:EDIT|FILE):|\Z)")
_NAMED = re.compile(r"(?m)" + _HEAD.format("(?:FILE|EDIT)"))
_HUNK = re.compile(r"(?ms)^<{5,} ?SEARCH\s*?\n(.*?)\n?^={5,}\s*?\n(.*?)\n?^>{5,} ?REPLACE")
_FENCED = re.compile(r"(?ms)^(`{3,})[^\n]*\n(.*?)\n?^\1\s*$")


class EditError(Exception):
    """The answer cannot be applied. The message goes back to the model."""


class ForbiddenPathError(EditError):
    """The answer writes where the role may not."""

    def __init__(self, path: str) -> None:
        super().__init__(f"You may not change {path}. Solve the task in other files.")
        self.path = path


class Edit(abc.ABC):
    path: str

    @abc.abstractmethod
    def apply(self, current: str | None) -> str:
        """New content of the file, given its present content."""


@dataclass(frozen=True, slots=True)
class Rewrite(Edit):
    path: str
    content: str

    def apply(self, current: str | None) -> str:
        return self.content.rstrip("\n") + "\n"


@dataclass(frozen=True, slots=True)
class Patch(Edit):
    path: str
    hunks: tuple[tuple[str, str], ...]

    def apply(self, current: str | None) -> str:
        text = current or ""
        for search, replace in self.hunks:
            start, end = _locate(search, text, self.path)
            text = text[:start] + replace + text[end:]
        return text


def parse_reply(reply: str, shown: tuple[ContextFile, ...]) -> list[Edit]:
    edits: list[Edit] = [Rewrite(_clean(path), body) for path, _, body in _REWRITE.findall(reply)]
    for path, body in _PATCH.findall(reply):
        hunks = tuple(_HUNK.findall(body))
        if hunks:
            edits.append(Patch(_clean(path), hunks))
    unread = [_clean(path) for path in _NAMED.findall(reply)
              if _clean(path) not in {edit.path for edit in edits}]
    if unread:
        raise EditError(f"The block for {unread[0]} could not be read. Put the content between "
                        "two lines with three backticks, right below the `FILE:` line.")
    if edits:
        return edits
    guess = _unnamed_rewrite(reply, shown)
    if guess is None:
        raise EditError("Your answer contained no file. Start each file with a line `FILE: path` "
                        "and put its complete content in a code block below.")
    return [guess]


def check_content(path: str, content: str) -> None:
    """Catch broken files before they cost a test run."""
    try:
        if path.endswith(".py"):
            ast.parse(content)
        elif path.endswith(".json"):
            json.loads(content)
        elif path.endswith(".toml"):
            tomllib.loads(content)
    except SyntaxError as exc:
        line = (exc.text or "").strip()
        raise EditError(f"{path} was not saved: {exc.msg} in line {exc.lineno}: `{line}`") from exc
    except ValueError as exc:
        raise EditError(f"{path} was not saved: {exc}") from exc


def check_interface(path: str, old: str | None, new: str, others: Mapping[str, str]) -> None:
    """Small models like to rename things. Refuse to lose a name that other files use."""
    lost = definitions(path, old or "") - definitions(path, new)
    used = sorted(name for name in lost
                  if any(re.search(rf"\b{name.rpartition('.')[2]}\b", text)
                         for other, text in others.items() if other != path))
    if used:
        raise EditError(f"{path} was not saved: it no longer defines {', '.join(used)}, which "
                        "other files use. Keep these names.")


def _unnamed_rewrite(reply: str, shown: tuple[ContextFile, ...]) -> Rewrite | None:
    """A lone code block is the file we asked for if it defines everything that file did."""
    blocks = [body for _, body in _FENCED.findall(reply)]
    candidates = [file for file in shown if file.editable and file.complete]
    if not blocks:
        return None
    body = max(blocks, key=len)
    for file in candidates:
        names = definitions(file.path, file.text)
        if names and names <= definitions(file.path, body):
            return Rewrite(file.path, body)
    return None


def _locate(search: str, text: str, path: str) -> tuple[int, int]:
    count = text.count(search)
    if search.strip() and count == 1:
        start = text.index(search)
        return start, start + len(search)
    if count > 1:
        raise EditError(f"A SEARCH block for {path} matches {count} places. Include more lines.")
    # Trailing blanks are the usual difference between what a model copies and the file.
    pattern = r"[ \t]*\n".join(re.escape(line.rstrip()) for line in search.splitlines())
    matches = list(re.finditer(pattern + r"[ \t]*", text)) if search.strip() else []
    if len(matches) != 1:
        raise EditError(f"A SEARCH block for {path} does not match the file. Copy the lines "
                        "exactly as shown, or send the whole file with FILE.")
    return matches[0].span()


def _clean(path: str) -> str:
    return path.strip("`*\"'").removeprefix("./").replace("\\", "/")
