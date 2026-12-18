"""Wiki pages and their frontmatter.

OKF v0.1 requires only `type`. `status` and typed `links` are servan's own additions, which the
spec allows because consumers have to tolerate unknown keys.
"""
from __future__ import annotations

import pathlib
import posixpath
import re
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


class WikiPage(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    path: pathlib.Path
    page_id: str
    frontmatter: Frontmatter | None
    body: str
    problem: str = Field(default="", description="what is wrong with the frontmatter, if known")


_FENCED = re.compile(r"(?ms)^[ \t]*(`{3,}|~{3,}).*?(?:^[ \t]*\1[ \t]*$|\Z)")
_INLINE_CODE = re.compile(r"(`+).+?\1")
_BODY_LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_SCHEME = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*:")
PAGE_SUFFIXES = ("", ".md")


def body_link_targets(body: str) -> list[str]:
    """Targets that can only mean a page, without their fragments.

    Images, code and links to other kinds of files are not the wiki's to judge.
    """
    prose = _INLINE_CODE.sub("", _FENCED.sub("", body))
    targets: list[str] = []
    for match in _BODY_LINK.finditer(prose):
        target = match.group(1).split("#", 1)[0]
        if (target and not _SCHEME.match(target)
                and posixpath.splitext(target)[1] in PAGE_SUFFIXES):
            targets.append(target)
    return targets


def resolve_link(target: str, page: WikiPage, known_ids: set[str]) -> list[str]:
    """Page ids the target may refer to, read from the root or from the page's folder."""
    target = target.removesuffix(".md")
    base = posixpath.dirname(page.page_id)
    candidates = (posixpath.normpath(target), posixpath.normpath(posixpath.join(base, target)))
    return [c for c in dict.fromkeys(candidates) if c in known_ids]
