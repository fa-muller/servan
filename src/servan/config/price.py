"""One entry of prices.toml, in USD per million tokens."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ModelPrice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_per_m: float = Field(ge=0)
    output_per_m: float = Field(ge=0)
    cached_per_m: float | None = Field(default=None, ge=0)

    def cost(self, tokens_in: int, tokens_out: int, tokens_cached: int) -> float:
        """USD. Without a cache rate, cached tokens cost the input rate."""
        cached_rate = self.input_per_m if self.cached_per_m is None else self.cached_per_m
        return (tokens_in * self.input_per_m + tokens_cached * cached_rate
                + tokens_out * self.output_per_m) / 1_000_000
