"""Turns what a failed check printed into a verdict."""
from __future__ import annotations

from .count_parser import CountParser
from .output_parser import OutputParser
from .pytest_parser import PytestParser
from .verdict import Verdict

PARSERS: tuple[OutputParser, ...] = (PytestParser(), CountParser())


def read_failure(output: str) -> Verdict:
    """A failed check. Output nobody understands still counts as failed, without numbers."""
    for parser in PARSERS:
        verdict = parser.parse(output)
        if verdict:
            return verdict
    return Verdict(passed=False, output=output)
