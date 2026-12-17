"""What a lint rule is. Rules live one per file in `rules/`."""
from __future__ import annotations

import abc
from collections.abc import Sequence

from .finding import Finding
from .page import WikiPage


class LintRule(abc.ABC):
    name: str

    @abc.abstractmethod
    def check(self, pages: Sequence[WikiPage]) -> list[Finding]:
        """Judge the loaded pages; rules never read the filesystem themselves."""
