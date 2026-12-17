"""What one role gets to see during one task."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .redactor import Redactor


@dataclass(frozen=True, slots=True)
class Access:
    """`files` are the confidential files the role may see; `redactor` is None for cleared roles."""
    may_read: Callable[[str], bool] = lambda _: True
    files: tuple[str, ...] = ()
    redactor: Redactor | None = None

    def outgoing(self, text: str) -> str:
        """Text as it may go to the role's model."""
        return self.redactor.redact(text) if self.redactor else text
