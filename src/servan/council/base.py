"""What the council needs from a model provider."""
from __future__ import annotations

import abc
import json

from pydantic import ValidationError

from ..errors import ServanError
from ..team.resolved_model import ResolvedModel
from .vote import Vote


class CouncilError(ServanError):
    """A backend is unreachable or its answer does not fit the vote schema."""


class VoterBackend(abc.ABC):
    @abc.abstractmethod
    def vote(self, voter: ResolvedModel, agent: str, lane: str,
             proposal: str, objection_digest: str | None) -> Vote:
        """`objection_digest` is None in the first round and anonymous afterwards."""

    @abc.abstractmethod
    def revise(self, editor: ResolvedModel, proposal: str, blocking_digest: str) -> str:
        """Return the proposal rewritten to resolve the blocking objections."""

    @abc.abstractmethod
    def boss_question(self, boss: ResolvedModel, topic: str,
                      unresolved: tuple[str, ...]) -> str:
        """Phrase the one question a human has to answer to end the deadlock."""


def parse_vote(reply: str, voter: ResolvedModel, agent: str, lane: str) -> Vote:
    """The JSON may sit in a sentence or a code block, as not every server enforces the format.

    A model may claim to be someone else, so the caller's agent and lane win.
    """
    answer = reply[reply.find("{"):reply.rfind("}") + 1]
    try:
        return Vote.model_validate({**json.loads(answer), "agent": agent, "lane": lane})
    except (TypeError, json.JSONDecodeError, ValidationError) as exc:
        raise CouncilError(f"vote from {voter.qualified_id} does not fit the schema: "
                           f"{exc}") from exc
