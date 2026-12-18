"""What the project's check says, in a form the loop can compare."""
from __future__ import annotations

import abc
import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Failure:
    """One failing test and what the runner printed about it."""
    test: str
    text: str


@dataclass(frozen=True, slots=True)
class Verdict:
    passed: bool
    output: str = ""
    passing: int | None = None
    failures: tuple[Failure, ...] = ()

    def worse_than(self, other: Verdict) -> bool:
        """Fewer tests pass, or the check printed no count where the other one did.

        A check that timed out or crashed has no count. A suite that no longer loads counts as
        zero, and nothing is worse than a check that passed.
        """
        if self.passed or other.passed:
            return other.passed and not self.passed
        if self.passing is None or other.passing is None:
            return self.passing is None and other.passing is not None
        return self.passing < other.passing


class OutputParser(abc.ABC):
    """Understands the output of one test runner."""

    @abc.abstractmethod
    def parse(self, output: str) -> Verdict | None:
        """None when the output comes from another runner."""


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


PARSERS: tuple[OutputParser, ...] = (PytestParser(), CountParser())


def read_failure(output: str) -> Verdict:
    """A failed check. Output nobody understands still counts as failed, without numbers."""
    for parser in PARSERS:
        verdict = parser.parse(output)
        if verdict:
            return verdict
    return Verdict(passed=False, output=output)
