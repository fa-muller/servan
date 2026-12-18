"""JSON over HTTP for the voter backends.

A vote is a short answer in one piece, and Ollama's own API is not the OpenAI one, so the council
does not go through the streaming chat client that `servan run` uses for long answers.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from .base import CouncilError

# Reasoning models think for minutes before the first byte of an answer arrives.
PATIENCE_SECONDS = 600


def post_json(url: str, payload: dict[str, Any],
              headers: dict[str, str] | None = None, timeout: int = PATIENCE_SECONDS) -> Any:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        detail = exc.read(300).decode("utf-8", "replace").strip()
        raise CouncilError(f"{url} answered {exc.code}: {detail or exc.reason}") from exc
    except TimeoutError as exc:
        raise CouncilError(f"no answer from {url} within {timeout}s") from exc
    except OSError as exc:
        raise CouncilError(f"cannot reach {url} ({exc}); is the server running?") from exc
    except json.JSONDecodeError as exc:
        raise CouncilError(f"invalid JSON from {url}: {exc}") from exc


def text_at(body: Any, *path: str | int) -> str:
    """The reply text inside a response body."""
    value = body
    try:
        for key in path:
            value = value[key]
    except (KeyError, IndexError, TypeError) as exc:
        raise CouncilError(f"no text at {path} in the model's response") from exc
    if not isinstance(value, str):
        raise CouncilError(f"expected text at {path} in the model's response, got {value!r}")
    return value.strip()
