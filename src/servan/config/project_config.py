"""`.servan.toml` in a project root."""
from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from .entitlement import Entitlement


class ProjectCouncilConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True


class ProjectTeamConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    extra_agents: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()


class EngineKind(StrEnum):
    """Who does the work: servan with a plain model, or a coding agent with its own tools."""
    DIRECT = "direct"
    OPENCODE = "opencode"


class RunConfig(BaseModel):
    """`[run]`: how `servan run` works on a task and decides that it is done."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    engine: EngineKind = EngineKind.DIRECT
    check: str | None = Field(default=None, description="shell command that passes when done")
    setup: str | None = Field(default=None, description="shell command run once per worktree")
    attempts: int | None = Field(default=None, ge=1, le=50, description="per task")
    timeout_minutes: float = Field(default=20, gt=0, description="limit for one attempt")


class ProjectConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    profile: str = "local-36gb"
    roles: dict[str, str] = {}
    standards: tuple[str, ...] = ()
    team: ProjectTeamConfig = ProjectTeamConfig()
    council: ProjectCouncilConfig = ProjectCouncilConfig()
    run: RunConfig = RunConfig()
    entitlements: dict[str, Entitlement] = {}
