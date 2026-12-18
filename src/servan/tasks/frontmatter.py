"""Markdown with an optional YAML head between two `---` lines."""
from __future__ import annotations

import re
from pathlib import Path

import yaml
from pydantic import BaseModel, ValidationError

from ..config.loader import first_error
from ..errors import ConfigError

_OPENING = re.compile(r"---[ \t]*(\n|$)")
_CLOSING = re.compile(r"(?m)^---[ \t]*$")


def read_frontmatter[Head: BaseModel](path: Path, head: type[Head]) -> tuple[Head, str]:
    """The head of the file and the text below it. Without a head, the defaults of `head`."""
    try:
        # Editors on Windows put a byte order mark first, which would hide the opening line.
        text = path.read_text(encoding="utf-8-sig").strip()
    except UnicodeDecodeError as exc:
        raise ConfigError(f"{path} is not UTF-8; save it as UTF-8 and run again") from exc
    opening = _OPENING.match(text)
    if opening is None:
        return head(), text
    closing = _CLOSING.search(text, opening.end())
    if closing is None:
        raise ConfigError(f"{path}: unterminated frontmatter; close it with a line `---`")
    try:
        data = yaml.safe_load(text[opening.end():closing.start()])
    except yaml.YAMLError as exc:
        problem = getattr(exc, "problem", None) or " ".join(str(exc).split())
        raise ConfigError(f"{path}: invalid frontmatter: {problem}") from exc
    if not isinstance(data, dict | None):
        raise ConfigError(f"{path}: invalid frontmatter: write it as `key: value` lines")
    try:
        return head.model_validate(data or {}), text[closing.end():].strip()
    except ValidationError as exc:
        raise ConfigError(f"{path}: invalid frontmatter: {first_error(exc)}") from exc
