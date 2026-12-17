"""One problem found by `lint` or `check`."""
from __future__ import annotations

import pathlib
from dataclasses import dataclass
from enum import StrEnum


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class Finding:
    rule: str
    path: pathlib.Path
    message: str
    severity: Severity

    def __str__(self) -> str:
        return f"{self.severity}: {self.rule}: {self.path}: {self.message}"
