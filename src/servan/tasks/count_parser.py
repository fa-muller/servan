"""Reads the output of runners that only say how many tests passed."""
from __future__ import annotations

import re

from .output_parser import OutputParser
from .verdict import Verdict


class CountParser(OutputParser):
    """Runners that print one summary line: jest, vitest, cargo."""
    _PASSED = (re.compile(r"(?m)^\s*Tests:?\s.*?(\d+) passed"),
               re.compile(r"(?m)^test result: \w+\. (\d+) passed"))
    _NONE_PASSED = re.compile(r"(?m)^\s*Tests:?\s+\d+ failed(?!.*passed)")

    def parse(self, output: str) -> Verdict | None:
        for pattern in self._PASSED:
            found = pattern.findall(output)
            if found:
                return Verdict(passed=False, output=output, passing=sum(map(int, found)))
        if self._NONE_PASSED.search(output):
            return Verdict(passed=False, output=output, passing=0)
        return None
