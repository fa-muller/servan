"""What documents a finished task."""
from __future__ import annotations

import abc

from ..tasks import Task
from .workspace import Workspace


class TaskRecorder(abc.ABC):
    @abc.abstractmethod
    def record(self, workspace: Workspace, task: Task, since: str, proof: tuple[str, ...],
               attempts: int, model: str, refused: tuple[str, ...],
               revised: tuple[str, ...]) -> None:
        """Add documentation to the worktree. It is committed together with the change."""
