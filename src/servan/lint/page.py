"""A wiki page as the rules see it, and the links in its text."""
from __future__ import annotations

import pathlib
import posixpath
import re
from dataclasses import dataclass

from .okf_frontmatter import Frontmatter


@dataclass(frozen=True, slots=True)
class WikiPage:
    """`frontmatter` is None when the head is missing or invalid; `problem` then says why."""
    path: pathlib.Path
    page_id: str
    frontmatter: Frontmatter | None
    body: str
    problem: str = ""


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
