"""Adapters for the OpenCode server API, checked against v1.18.15.

OpenCode scopes sessions by project directory. Requests without a `directory` apply to the
directory the server was started in, so watching a project always passes its own.
"""
from __future__ import annotations

import http.client
import json
import pathlib
import urllib.parse
import urllib.request
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ValidationError

from ..config.model_spec import ModelSpec
from .base import SessionControl, SessionSource, WatchError
from .session import AgentSession

# ValueError covers an address that is no URL and a body that is not JSON.
_NO_ANSWER = (OSError, ValueError, http.client.HTTPException)


class _Created(BaseModel):
    id: str


class OpenCodeSessionSource(SessionSource):
    """The sessions of one project, stored ones included."""

    def __init__(self, base_url: str, models: Mapping[str, ModelSpec],
                 project: pathlib.Path, timeout: float = 5.0) -> None:
        self._base = base_url
        self._models = models
        self._directory = str(project.resolve())
        self._timeout = timeout

    def sessions(self) -> list[AgentSession]:
        statuses = self._get("/session/status")  # leaves out idle sessions
        try:
            busy = {key for key, status in statuses.items() if status.get("type") != "idle"}
            return [self._session(item, item["id"] in busy) for item in self._get("/session")]
        except (AttributeError, KeyError, TypeError, ValidationError) as exc:
            raise WatchError(f"unexpected session data from {self._base}: {exc!r}; "
                             "this OpenCode version may not be supported") from exc

    def _session(self, item: dict[str, Any], busy: bool) -> AgentSession:
        model = item.get("model") or {}
        tokens = item.get("tokens") or {}
        cache = tokens.get("cache") or {}
        alias, spec = self._resolve(model.get("id"), model.get("providerID"))
        return AgentSession(
            session_id=item["id"],
            role=item.get("agent"),
            model_alias=alias,
            provider_id=model.get("providerID"),
            directory=item.get("directory"),
            busy=busy,
            tokens_in_context=self._context_tokens(item["id"]) if busy else None,
            ctx=spec.ctx if spec else None,
            cost=item.get("cost") or 0.0,
            # OpenCode reports cache reads and writes outside `input`, reasoning outside `output`.
            tokens_in=(tokens.get("input") or 0) + (cache.get("write") or 0),
            tokens_out=(tokens.get("output") or 0) + (tokens.get("reasoning") or 0),
            tokens_cached=cache.get("read") or 0,
        )

    def _context_tokens(self, session_id: str) -> int:
        """Size of the last finished turn. The reply being written has no total yet."""
        for message in reversed(self._get(f"/session/{session_id}/message")):
            total = (message["info"].get("tokens") or {}).get("total")
            if total:
                return int(total)
        return 0

    def _resolve(self, model_id: str | None,
                 provider: str | None) -> tuple[str | None, ModelSpec | None]:
        matches = [(alias, spec) for alias, spec in self._models.items() if spec.id == model_id]
        exact = [match for match in matches if match[1].provider == provider]
        return next(iter(exact or matches), (None, None))

    def _get(self, path: str) -> Any:
        try:
            return _request("GET", self._base, path, self._directory, timeout=self._timeout)
        except _NO_ANSWER as exc:
            raise WatchError(f"cannot poll the OpenCode server at {self._base} ({exc}); "
                             "is `opencode serve` running?") from exc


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
        prompt: dict[str, Any] = {"parts": [{"type": "text", "text": note}]}
        if session.role:
            prompt["agent"] = session.role
        self._send("POST", f"/session/{created.id}/prompt_async", session, prompt)
        # Last, so a failure above still leaves the old transcript to recover from.
        self._send("DELETE", old, session)

    def _send(self, method: str, path: str, session: AgentSession,
              body: dict[str, Any] | None = None) -> Any:
        try:
            return _request(method, self._base, path, session.directory, body, self._timeout)
        except _NO_ANSWER as exc:
            raise WatchError(f"respawn of {session.session_id} stopped at "
                             f"{method} {path}: {exc}") from exc


def _request(method: str, base_url: str, path: str, directory: str | None,
             body: dict[str, Any] | None = None, timeout: float = 5.0) -> Any:
    query = f"?{urllib.parse.urlencode({'directory': directory})}" if directory else ""
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}{query}", method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = response.read()
    return json.loads(payload) if payload else None
