"""What a role may see and write, from `[entitlements.<role>]` in .servan.toml."""
from __future__ import annotations

import fnmatch

from pydantic import BaseModel, ConfigDict


class Entitlement(BaseModel):
    """Glob patterns over posix paths. `*` crosses folders, and `deny` beats `write`."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    read: tuple[str, ...] = ("*",)
    write: tuple[str, ...] = ("*",)
    deny: tuple[str, ...] = ()
    confidential: bool = False

    def may_read(self, rel: str) -> bool:
        return matches(rel, self.read)

    def may_write(self, rel: str) -> bool:
        return matches(rel, self.write) and not protects(rel, self.deny)


def matches(rel: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatchcase(rel, pattern) for pattern in patterns)


def protects(rel: str, patterns: tuple[str, ...]) -> bool:
    """Like `matches`, but blind to case, as Windows and macOS open `data/x` for `Data/X`."""
    return matches(rel.casefold(), tuple(pattern.casefold() for pattern in patterns))
