"""The `[data]` table of .servan.toml."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class DataConfig(BaseModel):
    """`[data]`: files that only cleared roles with a local model may see."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    confidential: tuple[str, ...] = ()
    identifying: tuple[str, ...] = Field(
        default=(), description="columns of these files that identify people; all if empty")
