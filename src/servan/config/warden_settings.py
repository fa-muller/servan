"""`[warden]` in profiles.toml: how full a context may get before servan steps in."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator


class WardenSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    soft: float = Field(default=0.70, gt=0, lt=1, description="ask for a progress note")
    hard: float = Field(default=0.85, gt=0, lt=1, description="replace the session")

    @model_validator(mode="after")
    def _soft_below_hard(self) -> WardenSettings:
        if self.soft >= self.hard:
            raise ValueError("soft must be below hard")
        return self
