"""Reads the output of pytest."""
from __future__ import annotations

import re

from .output_parser import OutputParser
from .verdict import Failure, Verdict


class PytestParser(OutputParser):
    _SUMMARY = re.compile(r"(?m)^(?:=+ )?((?:\d+ [a-z]+(?:, )?)+) in [\d.]+s")
    _SECTION = re.compile(r"(?m)^_{3,} (.+?) _{3,}$")
    _END = re.compile(r"(?m)^=+ (?:short test summary|warnings summary|\d+ )")

    def parse(self, output: str) -> Verdict | None:
        # A test can print a summary of its own. The runner's comes last.
        summaries = self._SUMMARY.findall(output)
        if not summaries:
            return None
        passed = re.search(r"(\d+) passed", summaries[-1])
        heads = list(self._SECTION.finditer(output))
        failures = []
        for index, head in enumerate(heads):
            stop = heads[index + 1].start() if index + 1 < len(heads) else len(output)
            end = self._END.search(output, head.end(), stop)
            text = output[head.end():end.start() if end else stop].strip("\n")
            failures.append(Failure(head[1], text))
        return Verdict(passed=False, output=output, passing=int(passed[1]) if passed else 0,
                       failures=tuple(failures))
