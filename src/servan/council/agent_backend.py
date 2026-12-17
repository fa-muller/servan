"""Voting through a coding agent, for providers only the agent can reach."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from ..agents import AgentError, CodingAgent
from ..logging_setup import get_logger
from ..team.resolved_model import ResolvedModel
from .base import CouncilError, VoterBackend, parse_vote
from .http import PATIENCE_SECONDS
from .prompts import Messages, boss_messages, revise_messages, vote_messages
from .vote import Vote

_log = get_logger("council.agent")


class AgentVoterBackend(VoterBackend):
    def __init__(self, agent: CodingAgent, timeout: float = PATIENCE_SECONDS) -> None:
        self._agent = agent
        self._timeout = timeout

    def vote(self, voter: ResolvedModel, agent: str, lane: str,
             proposal: str, objection_digest: str | None) -> Vote:
        messages = vote_messages(agent, lane, proposal, objection_digest)
        messages[0]["content"] += ("\n\nReply with a single JSON object and nothing else. "
                                   f"Schema:\n{json.dumps(Vote.model_json_schema())}")
        try:
            return self._parsed_vote(voter, messages, agent, lane)
        except (AgentError, CouncilError) as exc:
            # Nothing enforces the schema here, and an agent run can stall.
            _log.warning("asking %s again: %s", agent, exc)
            return self._parsed_vote(voter, messages, agent, lane)

    def _parsed_vote(self, voter: ResolvedModel, messages: Messages, agent: str,
                     lane: str) -> Vote:
        reply = self._ask(voter, messages)
        return parse_vote(reply[reply.find("{"):reply.rfind("}") + 1], voter, agent, lane)

    def revise(self, editor: ResolvedModel, proposal: str, blocking_digest: str) -> str:
        return self._ask(editor, revise_messages(proposal, blocking_digest))

    def boss_question(self, boss: ResolvedModel, topic: str,
                      unresolved: tuple[str, ...]) -> str:
        return self._ask(boss, boss_messages(topic, unresolved))

    def _ask(self, model: ResolvedModel, messages: Messages) -> str:
        prompt = "\n\n".join(message["content"] for message in messages)
        # An empty folder: the voter judges the proposal and has no files to change.
        with tempfile.TemporaryDirectory(prefix="servan-council-",
                                         ignore_cleanup_errors=True) as folder:
            return self._agent.work(prompt, Path(folder), model, timeout=self._timeout).text
