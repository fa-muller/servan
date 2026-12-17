"""Expected failures. The message is shown to the user; the CLI exits with `exit_code`."""
from __future__ import annotations


class ServanError(Exception):
    exit_code = 1


class ConfigError(ServanError):
    """Invalid, missing or inconsistent configuration."""
    exit_code = 2


class ProcessError(ServanError):
    """An external command failed. `output` is everything it printed."""

    def __init__(self, message: str, output: str = "") -> None:
        super().__init__(message)
        self.output = output


class MissingToolError(ProcessError):
    """An external command is not installed."""
    exit_code = 2
