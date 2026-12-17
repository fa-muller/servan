"""A coding agent that works on files without a human in the loop."""
from __future__ import annotations

import abc
from dataclasses import dataclass
from pathlib import Path

from ..errors import ServanError
from ..team.resolved_model import ResolvedModel


class AgentError(ServanError):
    """The agent could not run or answered with an error."""


@dataclass(frozen=True, slots=True)
class Usage:
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_cached: int = 0
    cost: float = 0.0

    def __add__(self, other: Usage) -> Usage:
        return Usage(self.tokens_in + other.tokens_in, self.tokens_out + other.tokens_out,
                     self.tokens_cached + other.tokens_cached, self.cost + other.cost)


@dataclass(frozen=True, slots=True)
class AgentReply:
    text: str
    usage: Usage


class CodingAgent(abc.ABC):
    @abc.abstractmethod
    def work(self, prompt: str, cwd: Path, model: ResolvedModel,
             role: str | None = None, timeout: float | None = None) -> AgentReply:
        """One turn in a fresh session. Without a role file the agent's defaults apply."""
