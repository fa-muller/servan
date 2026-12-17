"""Voting through any provider that speaks the OpenAI chat API."""
from __future__ import annotations

import os
from typing import Any

from ..config.provider import ProviderConfig
from ..errors import ConfigError
from ..team.resolved_model import ResolvedModel
from . import http
from .base import VoterBackend, parse_vote
from .prompts import Messages, boss_messages, revise_messages, vote_messages
from .vote import Vote


class OpenAICompatibleVoterBackend(VoterBackend):
    def __init__(self, provider: ProviderConfig) -> None:
        self._provider = provider
        self._url = f"{(provider.base_url or '').rstrip('/')}/chat/completions"

    def vote(self, voter: ResolvedModel, agent: str, lane: str,
             proposal: str, objection_digest: str | None) -> Vote:
        schema = {"name": "vote", "strict": True, "schema": Vote.model_json_schema()}
        reply = self._chat(voter, vote_messages(agent, lane, proposal, objection_digest),
                           response_format={"type": "json_schema", "json_schema": schema})
        return parse_vote(reply, voter, agent, lane)

    def revise(self, editor: ResolvedModel, proposal: str, blocking_digest: str) -> str:
        return self._chat(editor, revise_messages(proposal, blocking_digest))

    def boss_question(self, boss: ResolvedModel, topic: str,
                      unresolved: tuple[str, ...]) -> str:
        return self._chat(boss, boss_messages(topic, unresolved))

    def _chat(self, model: ResolvedModel, messages: Messages, **options: Any) -> str:
        body = http.post_json(self._url, {"model": model.model_id, "messages": messages,
                                          **options}, headers=self._headers())
        return http.text_at(body, "choices", 0, "message", "content")

    def _headers(self) -> dict[str, str]:
        key = self._provider.api_key
        if self._provider.api_key_env:
            key = os.environ.get(self._provider.api_key_env, "")
            if not key:
                raise ConfigError(
                    f"environment variable {self._provider.api_key_env} is not set")
        return {"Authorization": f"Bearer {key}"} if key else {}
