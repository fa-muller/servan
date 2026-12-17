"""Which role may write which file. Code checks every change against it."""
from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

from ..config.entitlement import Entitlement
from ..files import is_test_path

# Files that steer servan, the checks or the delivery. No agent gets to move its own goalposts.
CONTROL_FILES = (".servan.toml", ".servan/*", ".beads/*", ".git*", ".github/*", ".opencode/*",
                 "opencode.json", "STANDARDS.md", "AGENTS*.md", "CLAUDE.md", "wiki/*", "raw/*",
                 "tools/wiki-status.sh")


class Role(StrEnum):
    ENGINEER = "engineer"
    TESTER = "tester"


class EntitlementPolicy:
    def __init__(self, configured: Mapping[str, Entitlement]) -> None:
        self._configured = configured

    def allows(self, role: Role, rel: str, existing_tests: frozenset[str] = frozenset()) -> bool:
        """The tester owns the tests. The engineer may add tests but not touch existing ones."""
        if CONTROL.allows(rel) or not self._configured.get(role, Entitlement()).allows(rel):
            return False
        return is_test_path(rel) if role is Role.TESTER else rel not in existing_tests


CONTROL = Entitlement(write=CONTROL_FILES)
