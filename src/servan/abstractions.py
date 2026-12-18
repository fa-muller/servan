"""Protocols shared across packages. Package-specific ones live beside their service."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Protocol


class ProcessRunner(Protocol):
    def run(self, *argv: str, cwd: Path | None = None, stdin: str = "",
            timeout: float | None = None) -> str:
        """Return stdout; raise ProcessError on a non-zero exit or after `timeout` seconds."""
        ...


class Clock(Protocol):
    def now(self) -> datetime: ...

    def sleep(self, seconds: float) -> None: ...
