"""Wiki pages and their frontmatter.

OKF v0.1 requires only `type`. `status` and typed `links` are servan's own additions, which the
spec allows because consumers have to tolerate unknown keys.
"""
from __future__ import annotations

import pathlib
import posixpath
import re
from datetime import date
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
    timestamp: date | str | None = None
    status: Literal["current", "draft", "superseded"] | None = None
    links: tuple[TypedLink, ...] = ()


class WikiPage(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    path: pathlib.Path
    page_id: str
    frontmatter: Frontmatter | None
    body: str


_BODY_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def body_link_targets(body: str) -> list[str]:
    """Internal link targets, without their fragments."""
    targets: list[str] = []
    for match in _BODY_LINK.finditer(body):
        target = match.group(1).split("#", 1)[0]
        if target and not target.startswith(("http://", "https://", "mailto:")):
            targets.append(target)
    return targets


def resolve_link(target: str, page: WikiPage, known_ids: set[str]) -> list[str]:
    """Page ids the target may refer to, read from the root or from the page's folder."""
    target = target.removesuffix(".md")
    base = posixpath.dirname(page.page_id)
    candidates = (posixpath.normpath(target), posixpath.normpath(posixpath.join(base, target)))
    return [c for c in dict.fromkeys(candidates) if c in known_ids]
