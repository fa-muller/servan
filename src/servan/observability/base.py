"""What the watch daemon needs from an agent runtime."""
from __future__ import annotations

import abc

from ..errors import ServanError
from .session import AgentSession


class WatchError(ServanError):
    """The OpenCode server is unreachable or answered in an unexpected shape."""
    exit_code = 2


class SessionSource(abc.ABC):
    @abc.abstractmethod
    def sessions(self) -> list[AgentSession]: ...


class SessionControl(abc.ABC):
    @abc.abstractmethod
    def respawn(self, session: AgentSession, note: str) -> None:
        """Replace the session with a fresh one in the same role, opened with `note`."""
