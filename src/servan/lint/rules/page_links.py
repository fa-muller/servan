"""The links a page makes, in its body and in its frontmatter, and the pages they lead to."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from ..page import WikiPage, body_link_targets, resolve_link


@dataclass(frozen=True, slots=True)
class PageLink:
    """`rel` is None for a markdown link in the body. A broken link has no `page_ids`."""
    target: str
    rel: str | None
    page_ids: tuple[str, ...]


def page_links(page: WikiPage, known_ids: set[str]) -> Iterator[PageLink]:
    """The links of the body, then the typed ones of the frontmatter."""
    for target in body_link_targets(page.body):
        yield PageLink(target, None, tuple(resolve_link(target, page, known_ids)))
    if page.frontmatter is not None:
        for link in page.frontmatter.links:
            yield PageLink(link.target, link.rel,
                           tuple(resolve_link(link.target, page, known_ids)))
