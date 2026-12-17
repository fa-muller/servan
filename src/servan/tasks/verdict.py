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
        """Only when both counted their tests. A suite that no longer loads counts as zero."""
        if self.passing is None or other.passing is None:
            return False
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
        summary = self._SUMMARY.search(output)
        if summary is None:
            return None
        counts = {word.rstrip("s"): int(number) for number, word in
                  re.findall(r"(\d+) ([a-z]+)", summary[1])}
        heads = list(self._SECTION.finditer(output))
        failures = []
        for index, head in enumerate(heads):
            stop = heads[index + 1].start() if index + 1 < len(heads) else len(output)
            end = self._END.search(output, head.end(), stop)
            text = output[head.end():end.start() if end else stop].strip("\n")
            failures.append(Failure(head[1], text))
        return Verdict(passed=False, output=output, passing=counts.get("passed", 0),
                       failures=tuple(failures))


class CountParser(OutputParser):
    """Runners that print one summary line: jest, vitest, cargo."""
    _PATTERNS = (re.compile(r"(?m)^\s*Tests:?\s.*?(\d+) passed"),
                 re.compile(r"(?m)^\s*Tests:?\s+(?:\d+ failed)()(?!.*passed)"),
                 re.compile(r"(?m)^test result: \w+\. (\d+) passed"))

    def parse(self, output: str) -> Verdict | None:
        for pattern in self._PATTERNS:
            found = pattern.findall(output)
            if found:
                return Verdict(passed=False, output=output,
                               passing=sum(int(number or 0) for number in found))
        return None


PARSERS: tuple[OutputParser, ...] = (PytestParser(), CountParser())


def read_failure(output: str) -> Verdict:
    """A failed check. Output nobody understands still counts as failed, without numbers."""
    for parser in PARSERS:
        verdict = parser.parse(output)
        if verdict:
            return verdict
    return Verdict(passed=False, output=output)
