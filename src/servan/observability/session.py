"""One OpenCode session."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class AgentSession(BaseModel):
    model_config = ConfigDict(frozen=True)

    session_id: str
    role: str | None = None
    model_alias: str | None = None
    provider_id: str | None = None
    directory: str | None = None
    busy: bool = False
    tokens_in_context: int | None = Field(default=None, ge=0, description="known while busy")
    ctx: int | None = Field(default=None, ge=1024)
    cost: float = 0.0
    tokens_in: int = Field(default=0, description="without cached tokens")
    tokens_out: int = 0
    tokens_cached: int = 0

    @property
    def fill(self) -> float | None:
        """Share of the context window in use, or None when either side is unknown."""
        if self.ctx is None or self.tokens_in_context is None:
            return None
        return min(self.tokens_in_context / self.ctx, 1.0)
