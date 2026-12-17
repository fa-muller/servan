"""What a role may write, from `[entitlements.<role>]` in .servan.toml."""
from __future__ import annotations

import fnmatch

from pydantic import BaseModel, ConfigDict


class Entitlement(BaseModel):
    """Glob patterns over posix paths. `*` crosses folders, and `deny` beats `write`."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    write: tuple[str, ...] = ("*",)
    deny: tuple[str, ...] = ()

    def allows(self, rel: str) -> bool:
        return _matches(rel, self.write) and not _matches(rel, self.deny)


def _matches(rel: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatchcase(rel, pattern) for pattern in patterns)
