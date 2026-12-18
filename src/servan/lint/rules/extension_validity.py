"""Timestamps are ISO dates and no typed link treats a superseded page as current."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from ..base import LintRule
from ..finding import Finding, Severity
from ..page import WikiPage, resolve_link


class ExtensionValidityRule(LintRule):
    name = "extension-validity"

    def check(self, pages: Sequence[WikiPage]) -> list[Finding]:
        known = {p.page_id for p in pages}
        superseded = {p.page_id for p in pages
                      if p.frontmatter is not None and p.frontmatter.status == "superseded"}
        findings: list[Finding] = []
        for page in sorted(pages, key=lambda p: p.page_id):
            fm = page.frontmatter
            if fm is None:
                continue
            if isinstance(fm.timestamp, str):
                try:
                    datetime.fromisoformat(fm.timestamp)
                except ValueError:
                    findings.append(Finding(self.name, page.path,
                                            f"non-ISO timestamp: {fm.timestamp!r}",
                                            Severity.WARNING))
            for link in fm.links:
                if link.rel == "supersedes":
                    continue
                # Resolved as the link rule does, or `old.md` beside the page goes unnoticed.
                findings += [Finding(
                    self.name, page.path,
                    f"links to superseded page {target_id!r} as current (rel={link.rel})",
                    Severity.WARNING)
                    for target_id in resolve_link(link.target, page, known)
                    if target_id in superseded]
        return findings
