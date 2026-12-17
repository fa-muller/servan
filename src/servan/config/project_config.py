"""`.servan.toml` in a project root."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ProjectCouncilConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True


class ProjectTeamConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    extra_agents: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()


class RunConfig(BaseModel):
    """`[run]`: how `servan run` works on a task and decides that it is done."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    check: str | None = Field(default=None, description="shell command that passes when done")
    setup: str | None = Field(default=None, description="shell command run once per worktree")
    attempts: int = Field(default=3, ge=1, le=10)
    timeout_minutes: float = Field(default=20, gt=0, description="limit for one agent turn")


class ProjectConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    profile: str = "local-36gb"
    roles: dict[str, str] = {}
    standards: tuple[str, ...] = ()
    team: ProjectTeamConfig = ProjectTeamConfig()
    council: ProjectCouncilConfig = ProjectCouncilConfig()
    run: RunConfig = RunConfig()
