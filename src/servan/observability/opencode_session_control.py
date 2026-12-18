"""Replaces a session through the OpenCode server."""
from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, JsonValue, ValidationError

from .opencode_http import NO_ANSWER, request
from .session import AgentSession
from .session_control import SessionControl
from .watch_error import WatchError


class _Created(BaseModel):
    id: str


class OpenCodeSessionControl(SessionControl):
    def __init__(self, base_url: str, timeout: float = 10.0) -> None:
        self._base = base_url
        self._timeout = timeout

    def respawn(self, session: AgentSession, note: str) -> None:
        old = f"/session/{session.session_id}"
        self._send("POST", f"{old}/abort", session)
        answer = self._send("POST", "/session", session,
                            {"title": f"warden respawn: {session.role or 'default agent'}"})
        try:
            created = _Created.model_validate(answer)
        except ValidationError as exc:
            raise WatchError(f"respawn of {session.session_id} stopped: OpenCode did not name the "
                             "new session; this OpenCode version may not be supported") from exc
        prompt: dict[str, JsonValue] = {"parts": [{"type": "text", "text": note}]}
        if session.role:
            prompt["agent"] = session.role
        self._send("POST", f"/session/{created.id}/prompt_async", session, prompt)
        # Last, so a failure above still leaves the old transcript to recover from.
        self._send("DELETE", old, session)

    def _send(self, method: str, path: str, session: AgentSession,
              body: Mapping[str, JsonValue] | None = None) -> JsonValue:
        try:
            return request(method, self._base, path, session.directory, body, self._timeout)
        except NO_ANSWER as exc:
            raise WatchError(f"respawn of {session.session_id} stopped at "
                             f"{method} {path}: {exc}") from exc
