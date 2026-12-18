"""What a test runner's output has to be turned into."""
from __future__ import annotations

import abc

from .verdict import Verdict


class OutputParser(abc.ABC):
    """Understands the output of one test runner."""

    @abc.abstractmethod
    def parse(self, output: str) -> Verdict | None:
        """None when the output comes from another runner."""
