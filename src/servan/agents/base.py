"""A coding agent that works on files without a human in the loop."""
from __future__ import annotations

import abc
from dataclasses import dataclass
from pathlib import Path

from ..errors import ServanError
from ..llm.usage import Usage
from ..team.resolved_model import ResolvedModel


class AgentError(ServanError):
    """The agent could not run or answered with an error."""


@dataclass(frozen=True, slots=True)
class AgentReply:
    text: str
    usage: Usage


class CodingAgent(abc.ABC):
    @abc.abstractmethod
    def work(self, prompt: str, cwd: Path, model: ResolvedModel,
             role: str | None = None, timeout: float | None = None) -> AgentReply:
        """One turn in a fresh session. Without a role file the agent's defaults apply."""
