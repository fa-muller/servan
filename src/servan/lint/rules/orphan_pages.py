"""Every page is linked from somewhere."""
from __future__ import annotations

from collections.abc import Sequence

from ..base import LintRule
from ..finding import Finding, Severity
from ..page import WikiPage
from .page_links import page_links

_EXEMPT_FILENAMES = {"index.md", "log.md", "status.md"}


class OrphanPagesRule(LintRule):
    name = "orphan-pages"

    def check(self, pages: Sequence[WikiPage]) -> list[Finding]:
        known = {p.page_id for p in pages}
        inbound = {page_id for page in pages for link in page_links(page, known)
                   for page_id in link.page_ids}
        findings: list[Finding] = []
        for page in sorted(pages, key=lambda p: p.page_id):
            if page.path.name in _EXEMPT_FILENAMES or page.page_id in inbound:
                continue
            findings.append(Finding(self.name, page.path,
                                    "orphan page, nothing links to it", Severity.WARNING))
        return findings
