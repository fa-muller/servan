"""Reads the edits out of a model's plain text answer and checks what they would save."""
from __future__ import annotations

import ast
import json
import re
import tomllib
from collections.abc import Mapping

from ..context import ContextFile, definitions
from .edit import Edit, EditError
from .patch import Patch
from .rewrite import Rewrite

_HEAD = r"^[#*\s]*{}:?[*\s]*`?([^\s`*]+)`?[*\s]*?\n+"
_REWRITE = re.compile(r"(?ms)" + _HEAD.format("FILE") + r"(`{3,})[^\n]*\n(.*?)\n?^\2\s*$")
_PATCH = re.compile(r"(?ms)" + _HEAD.format("EDIT") + r"(.*?)(?=^[#*\s]*(?:EDIT|FILE):|\Z)")
_NAMED = re.compile(r"(?m)" + _HEAD.format("(?:FILE|EDIT)"))
_HUNK = re.compile(r"(?ms)^<{5,} ?SEARCH\s*?\n(.*?)\n?^={5,}\s*?\n(.*?)\n?^>{5,} ?REPLACE")
_FENCED = re.compile(r"(?ms)^(`{3,})[^\n]*\n(.*?)\n?^\1\s*$")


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


def _clean(path: str) -> str:
    return path.strip("`*\"'").removeprefix("./").replace("\\", "/")
