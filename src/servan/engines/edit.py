"""One change to one file, as a model asked for it."""
from __future__ import annotations

import abc


class EditError(Exception):
    """The answer cannot be applied. The message goes back to the model."""


class ForbiddenPathError(EditError):
    """The answer writes where the role may not."""

    def __init__(self, path: str) -> None:
        super().__init__(f"You may not change {path}. Solve the task in other files.")
        self.path = path


class Edit(abc.ABC):
    path: str

    @abc.abstractmethod
    def apply(self, current: str | None) -> str:
        """New content of the file, given its present content."""
