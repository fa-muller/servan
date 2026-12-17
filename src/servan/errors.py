"""Expected failures. The message is shown to the user; the CLI exits with `exit_code`."""
from __future__ import annotations


class ServanError(Exception):
    exit_code = 1


class ConfigError(ServanError):
    """Invalid, missing or inconsistent configuration."""
    exit_code = 2


class ProcessError(ServanError):
    """An external command ran and failed."""


class MissingToolError(ProcessError):
    """An external command is not installed."""
    exit_code = 2
