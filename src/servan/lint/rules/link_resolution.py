"""Every link resolves to a page in wiki/ or specs/."""
from __future__ import annotations

from collections.abc import Sequence

from ..base import LintRule
from ..finding import Finding, Severity
from ..page import WikiPage
from .page_links import page_links


class LinkResolutionRule(LintRule):
    name = "link-resolution"

    def check(self, pages: Sequence[WikiPage]) -> list[Finding]:
        known = {p.page_id for p in pages}
        findings: list[Finding] = []
        for page in sorted(pages, key=lambda p: p.page_id):
            for link in page_links(page, known):
                if not link.page_ids:
                    kind = "markdown link" if link.rel is None else f"typed link ({link.rel})"
                    findings.append(Finding(self.name, page.path,
                                            f"broken {kind}: {link.target}", Severity.ERROR))
        return findings
