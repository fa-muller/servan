"""One entry of models.toml."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class ModelSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str
    id: str
    ctx: int | None = Field(default=None, ge=1024, description="context window in tokens")
    options: dict[str, JsonValue] = Field(default={}, description="extra fields of each request")
