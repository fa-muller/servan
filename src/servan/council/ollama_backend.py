"""Voting through Ollama's native API, which enforces the JSON schema."""
from __future__ import annotations

from typing import Any

from ..team.resolved_model import ResolvedModel
from . import http
from .base import VoterBackend, parse_vote
from .prompts import Messages, boss_messages, revise_messages, vote_messages
from .vote import Vote


class OllamaVoterBackend(VoterBackend):
    def __init__(self, base_url: str = "http://localhost:11434") -> None:
        self._url = f"{base_url.rstrip('/')}/api/chat"

    def vote(self, voter: ResolvedModel, agent: str, lane: str,
             proposal: str, objection_digest: str | None) -> Vote:
        reply = self._chat(voter, vote_messages(agent, lane, proposal, objection_digest),
                           format=Vote.model_json_schema())
        return parse_vote(reply, voter, agent, lane)

    def revise(self, editor: ResolvedModel, proposal: str, blocking_digest: str) -> str:
        return self._chat(editor, revise_messages(proposal, blocking_digest))

    def boss_question(self, boss: ResolvedModel, topic: str,
                      unresolved: tuple[str, ...]) -> str:
        return self._chat(boss, boss_messages(topic, unresolved))

    def _chat(self, model: ResolvedModel, messages: Messages, **options: Any) -> str:
        body = http.post_json(self._url, {"model": model.model_id, "messages": messages,
                                          "stream": False, **options})
        return http.text_at(body, "message", "content")
