"""Every page has frontmatter with a `type`, the one field OKF requires."""
from __future__ import annotations

from collections.abc import Sequence

from ..base import LintRule
from ..finding import Finding, Severity
from ..page import WikiPage


class OkfConformanceRule(LintRule):
    name = "okf-conformance"

    def check(self, pages: Sequence[WikiPage]) -> list[Finding]:
        findings: list[Finding] = []
        for page in sorted(pages, key=lambda p: p.page_id):
            if page.frontmatter is None or not page.frontmatter.type.strip():
                reason = page.problem or "OKF v0.1 requires a non-empty `type`"
                findings.append(Finding(self.name, page.path,
                                        f"missing or invalid frontmatter: {reason}",
                                        Severity.ERROR))
        return findings
