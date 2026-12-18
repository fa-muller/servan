"""An edit that replaces passages of a file and keeps the rest."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .edit import Edit, EditError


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
