"""Markdown with a YAML head between two `---` lines, read and written in one place."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

import yaml

_OPENING = re.compile(r"---[ \t]*\n")
_CLOSING = re.compile(r"(?m)^---[ \t]*(?:\n|\Z)")
# What YAML reads as the same text without quotes. Anything else is quoted.
_PLAIN = re.compile(r"[A-Za-z][\w .-]*(?<! )")
_NOT_TEXT = frozenset({"true", "false", "null", "yes", "no", "on", "off"})


class FrontmatterError(ValueError):
    """The head is there and cannot be used. The message is a cause that fits after `it is`."""


@dataclass(frozen=True, slots=True)
class Document:
    """A text split at its head. `head` is the YAML between the two lines, None without them."""
    head: str | None
    body: str
    # As written, so that the text can be put together again without touching its last line.
    closing: str = "---\n"

    def fields(self) -> dict[str, Any]:
        """The head as a mapping, empty without a head."""
        try:
            data = yaml.safe_load(self.head or "")
        except yaml.YAMLError as exc:
            problem = getattr(exc, "problem", None)
            raise FrontmatterError("not valid YAML" + (f" ({problem})" if problem else "")) from exc
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise FrontmatterError("not a mapping; write it as `key: value` lines")
        return data

    def with_head(self, head: str) -> str:
        """The frontmatter again, with other content. The body follows it unchanged."""
        return f"---\n{head}{self.closing}"


def split(text: str) -> Document:
    """A rule further down belongs to the body, so only the first closing line counts."""
    opening = _OPENING.match(text)
    if opening is None:
        return Document(None, text)
    closing = _CLOSING.search(text, opening.end())
    if closing is None:
        raise FrontmatterError("opened with `---` and never closed; add the closing line")
    return Document(text[opening.end():closing.start()], text[closing.end():], closing[0])


def page_head(kind: str, title: str, day: date) -> list[str]:
    """The head of a page servan writes into the wiki, in the form the wiki's lint expects."""
    plain = _PLAIN.fullmatch(title) and title.lower() not in _NOT_TEXT
    return ["---", f"type: {kind}",
            f"title: {title if plain else json.dumps(title, ensure_ascii=False)}",
            f"timestamp: {day:%Y-%m-%d}", "status: current", "---"]
