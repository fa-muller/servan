"""One attempt by one model at one golden bead."""
from __future__ import annotations

import abc
from pathlib import Path

from ..team.resolved_model import ResolvedModel


class BeadTrial(abc.ABC):
    @abc.abstractmethod
    def trial(self, worktree: Path, bead: Path, model: ResolvedModel, role: str,
              timeout: float) -> bool:
        """Whether the bead's check passes once the model is done.

        The model and the check get `timeout` seconds each. Running out of time is a failure.
        """
