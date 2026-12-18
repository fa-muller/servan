"""How the watch daemon replaces a session that has run full."""
from __future__ import annotations

import abc

from .session import AgentSession


class SessionControl(abc.ABC):
    @abc.abstractmethod
    def respawn(self, session: AgentSession, note: str) -> None:
        """Replace the session with a fresh one in the same role, opened with `note`."""
