"""Requests to the OpenCode server API, checked against v1.18.15."""
from __future__ import annotations

import http.client
import json
import urllib.parse
import urllib.request
from collections.abc import Mapping

from pydantic import JsonValue

# ValueError covers an address that is no URL and a body that is not JSON.
NO_ANSWER = (OSError, ValueError, http.client.HTTPException)


def request(method: str, base_url: str, path: str, directory: str | None,
            body: Mapping[str, JsonValue] | None = None, timeout: float = 5.0) -> JsonValue:
    """The answer as JSON, or None for an empty one. Raises one of `NO_ANSWER`.

    OpenCode scopes sessions by project directory. A request without a `directory` applies to
    the directory the server was started in, so watching a project always passes its own.
    """
    query = f"?{urllib.parse.urlencode({'directory': directory})}" if directory else ""
    call = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}{query}", method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(call, timeout=timeout) as response:
        payload = response.read()
    return json.loads(payload) if payload else None
