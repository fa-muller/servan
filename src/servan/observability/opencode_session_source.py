"""Reads a project's sessions from the OpenCode server."""
from __future__ import annotations

import pathlib
from collections.abc import Mapping

from pydantic import BaseModel, Field, JsonValue, TypeAdapter, ValidationError

from ..agents.opencode_events import Metered
from ..config.model_spec import ModelSpec
from ..errors import first_error
from .opencode_http import NO_ANSWER, request
from .session import AgentSession
from .session_source import SessionSource
from .watch_error import WatchError


class _Status(BaseModel):
    """One value of `GET /session/status`."""
    type: str | None = None


class _Model(BaseModel):
    id: str | None = None
    provider_id: str | None = Field(default=None, alias="providerID")


class _Session(Metered):
    """One entry of `GET /session`."""
    id: str
    agent: str | None = None
    directory: str | None = None
    model: _Model = _Model()


class _Message(BaseModel):
    """One entry of `GET /session/{id}/message`."""
    info: Metered


_STATUSES = TypeAdapter(dict[str, _Status])
_SESSIONS = TypeAdapter(list[_Session])
_MESSAGES = TypeAdapter(list[_Message])


class OpenCodeSessionSource(SessionSource):
    """The sessions of one project, stored ones included."""

    def __init__(self, base_url: str, models: Mapping[str, ModelSpec],
                 project: pathlib.Path, timeout: float = 5.0) -> None:
        self._base = base_url
        self._models = models
        self._directory = str(project.resolve())
        self._timeout = timeout

    def sessions(self) -> list[AgentSession]:
        try:
            # The status answer leaves out idle sessions.
            statuses = _STATUSES.validate_python(self._get("/session/status"))
            busy = {key for key, status in statuses.items() if status.type != "idle"}
            return [self._session(item, item.id in busy)
                    for item in _SESSIONS.validate_python(self._get("/session"))]
        except ValidationError as exc:
            raise WatchError(f"unexpected session data from {self._base}: {first_error(exc)}; "
                             "this OpenCode version may not be supported") from exc

    def _session(self, item: _Session, busy: bool) -> AgentSession:
        alias, spec = self._resolve(item.model.id, item.model.provider_id)
        usage = item.usage
        return AgentSession(
            session_id=item.id,
            role=item.agent,
            model_alias=alias,
            provider_id=item.model.provider_id,
            directory=item.directory,
            busy=busy,
            tokens_in_context=self._context_tokens(item.id) if busy else None,
            ctx=spec.ctx if spec else None,
            cost=usage.cost,
            tokens_in=usage.tokens_in,
            tokens_out=usage.tokens_out,
            tokens_cached=usage.tokens_cached,
        )

    def _context_tokens(self, session_id: str) -> int:
        """Size of the last finished turn. The reply being written has no total yet."""
        messages = _MESSAGES.validate_python(self._get(f"/session/{session_id}/message"))
        return next((message.info.tokens.total for message in reversed(messages)
                     if message.info.tokens.total), 0)

    def _resolve(self, model_id: str | None,
                 provider: str | None) -> tuple[str | None, ModelSpec | None]:
        matches = [(alias, spec) for alias, spec in self._models.items() if spec.id == model_id]
        exact = [match for match in matches if match[1].provider == provider]
        return next(iter(exact or matches), (None, None))

    def _get(self, path: str) -> JsonValue:
        try:
            return request("GET", self._base, path, self._directory, timeout=self._timeout)
        except NO_ANSWER as exc:
            raise WatchError(f"cannot poll the OpenCode server at {self._base} ({exc}); "
                             "is `opencode serve` running?") from exc
