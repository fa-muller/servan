"""The head of a wiki page.

OKF v0.1 requires only `type`. `status` and typed `links` are servan's own additions, which the
spec allows because consumers have to tolerate unknown keys.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TypedLink(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    rel: Literal["supersedes", "extends", "contradicts", "relates"]
    target: str


class Frontmatter(BaseModel):
    model_config = ConfigDict(extra="allow", frozen=True)

    type: str = Field(min_length=1)
    title: str | None = None
    tags: tuple[str, ...] = ()
    timestamp: datetime | date | str | None = None
    status: Literal["current", "draft", "superseded"] | None = None
    links: tuple[TypedLink, ...] = ()
