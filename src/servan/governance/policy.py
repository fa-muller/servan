"""Who may see and write what. Code enforces it on every request and every change."""
from __future__ import annotations

from enum import StrEnum

from ..config.entitlement import Entitlement, protects
from ..config.project_config import ProjectConfig
from ..config.provider import Zone
from ..errors import ConfigError
from ..files import is_test_path
from ..team.resolved_model import ResolvedModel
from ..team.resolver import Team

# Files that steer servan, the checks or the delivery. No agent gets to move its own goalposts.
CONTROL_FILES = (".servan.toml", ".servan/*", ".beads/*", ".git*", ".github/*", ".opencode/*",
                 "opencode.json", "STANDARDS.md", "AGENTS*.md", "CLAUDE.md", "wiki/*", "raw/*",
                 "tools/wiki-status.sh", ".env", ".env.*")


class Role(StrEnum):
    """The roles every run has. A task can name any other role of the team to implement it."""
    ENGINEER = "engineer"
    TESTER = "tester"


class AccessPolicy:
    """Refuses configurations that would let confidential data leave the local zone."""

    def __init__(self, project: ProjectConfig, team: Team) -> None:
        self._confidential = project.data.confidential
        self.identifying_columns = project.data.identifying
        self._entitlements = project.entitlements
        self._team = team
        for role, entitlement in self._entitlements.items():
            if entitlement.confidential and self.model(role).provider.zone is not Zone.LOCAL:
                model = self.model(role)
                raise ConfigError(
                    f"role '{role}' may read confidential files, but its model {model.alias} runs "
                    f"at '{model.provider_name}', which is outside the local zone; give it a local "
                    "model or remove `confidential = true`")

    @property
    def confidential_patterns(self) -> tuple[str, ...]:
        return self._confidential

    def model(self, role: str) -> ResolvedModel:
        model = self._team.get(role)
        if model is None:
            raise ConfigError(f"role '{role}' has no model; add it to the profile or to [roles] "
                              "in .servan.toml")
        return model

    def is_confidential(self, rel: str) -> bool:
        return protects(rel, self._confidential)

    def cleared(self, role: str) -> bool:
        """For confidential files. Nobody is by default, local models included."""
        return self._entitlement(role).confidential

    def may_read(self, role: str, rel: str) -> bool:
        if self.is_confidential(rel) and not self.cleared(role):
            return False
        return self._entitlement(role).may_read(rel)

    def may_write(self, role: str, rel: str,
                  existing_tests: frozenset[str] = frozenset()) -> bool:
        """The tester owns the tests. Others may add tests but not touch existing ones."""
        if (protects(rel, CONTROL_FILES) or self.is_confidential(rel)
                or not self._entitlement(role).may_write(rel)):
            return False
        return is_test_path(rel) if role == Role.TESTER else rel not in existing_tests

    def _entitlement(self, role: str) -> Entitlement:
        return self._entitlements.get(role, Entitlement())
