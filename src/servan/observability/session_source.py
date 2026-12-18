"""Where servan learns which agent sessions exist."""
from __future__ import annotations

import abc

from .session import AgentSession


class SessionSource(abc.ABC):
    @abc.abstractmethod
    def sessions(self) -> list[AgentSession]: ...
