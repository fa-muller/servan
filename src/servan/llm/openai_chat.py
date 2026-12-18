"""Chat completions as llama.cpp, Ollama, vLLM and most hosted providers offer them."""
from __future__ import annotations

import http.client
import json
import os
import urllib.error
import urllib.request
from collections.abc import Iterable, Mapping, Sequence
from http import HTTPStatus

from pydantic import BaseModel, JsonValue, ValidationError

from ..config.price import ModelPrice
from ..config.provider import ProviderConfig
from ..errors import ConfigError
from .base import ChatModel, Completion, LlmError, Message
from .usage import Usage

ERROR_BODY_BYTES = 4_096


class _PromptDetails(BaseModel):
    cached_tokens: int | None = None


class _Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    prompt_tokens_details: _PromptDetails | None = None


class _Delta(BaseModel):
    content: str | None = None


class _Choice(BaseModel):
    delta: _Delta = _Delta()
    finish_reason: str | None = None


class _Chunk(BaseModel):
    choices: list[_Choice] = []
    usage: _Usage | None = None
    error: JsonValue = None


class OpenAIChatModel(ChatModel):
    """Answers are streamed, because proxies drop connections that stay silent for too long.

    `timeout` is the longest silence, not the length of the whole answer.
    """

    def __init__(self, provider: ProviderConfig, model_id: str, price: ModelPrice | None = None,
                 timeout: float = 300,
                 options: Mapping[str, JsonValue] | None = None) -> None:
        if provider.base_url is None:
            raise ConfigError(f"model '{model_id}' belongs to a provider without base_url; "
                              "servan can call openai-compatible providers only")
        self._provider = provider
        self._url = f"{provider.base_url.rstrip('/')}/chat/completions"
        self.name = model_id
        self._price = price
        self._timeout = timeout
        self._options = dict(options or {})

    def complete(self, messages: Sequence[Message], max_tokens: int,
                 temperature: float | None = None) -> Completion:
        sampling = {} if temperature is None else {"temperature": temperature}
        request = urllib.request.Request(self._url, headers=self._headers(), data=json.dumps({
            "model": self.name, "max_tokens": max_tokens, "stream": True,
            "stream_options": {"include_usage": True},
            "messages": [message.model_dump() for message in messages], **sampling,
            **self._options}).encode())
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                return self._collect(response)
        except urllib.error.HTTPError as exc:
            detail = exc.read(300).decode("utf-8", "replace").strip()
            if exc.code == HTTPStatus.BAD_REQUEST and sampling and "temperature" in detail:
                return self.complete(messages, max_tokens)
            raise LlmError(f"{self._url} answered {exc.code}: {detail or exc.reason}") from exc
        except TimeoutError as exc:
            raise LlmError(f"no answer from {self._url} within {self._timeout:.0f}s") from exc
        except OSError as exc:
            raise LlmError(f"cannot reach {self._url} ({exc}); is the server running?") from exc
        except http.client.HTTPException as exc:
            raise LlmError(f"the connection to {self._url} broke ({exc!r}); try again, and check "
                           "base_url if it keeps happening") from exc
        except ValidationError as exc:
            raise LlmError(f"unexpected answer from {self._url}: "
                           f"{exc.errors()[0]['msg']}") from exc

    def _collect(self, lines: Iterable[bytes]) -> Completion:
        text: list[str] = []
        usage, reason, plain = _Usage(), None, b""
        for line in lines:
            if not line.startswith(b"data:"):
                # Some servers answer 200 and put an error into a plain JSON body.
                plain += line[:ERROR_BODY_BYTES - len(plain)]
                continue
            payload = line.removeprefix(b"data:").strip()
            if payload == b"[DONE]":
                continue
            chunk = _Chunk.model_validate_json(payload)
            if chunk.error is not None:
                raise self._reported(chunk.error)
            usage = chunk.usage or usage
            for choice in chunk.choices:
                text.append(choice.delta.content or "")
                reason = choice.finish_reason or reason
        if reason is None:
            try:
                error = _Chunk.model_validate_json(plain).error
            except ValidationError:
                error = None
            if error is not None:
                raise self._reported(error)
            raise LlmError(f"{self._url} stopped in the middle of an answer")
        return Completion(text="".join(text), usage=self._usage(usage),
                          truncated=reason == "length")

    def _reported(self, error: JsonValue) -> LlmError:
        message = error.get("message") if isinstance(error, dict) else error
        return LlmError(f"{self._url} answered with an error: "
                        f"{message if isinstance(message, str) else json.dumps(error)}")

    def _usage(self, used: _Usage) -> Usage:
        details = used.prompt_tokens_details or _PromptDetails()
        cached = details.cached_tokens or 0
        fresh = used.prompt_tokens - cached
        price = self._price
        cost = 0.0 if price is None else price.cost(fresh, used.completion_tokens, cached)
        return Usage(fresh, used.completion_tokens, cached, cost)

    def _headers(self) -> dict[str, str]:
        key = self._provider.api_key
        if self._provider.api_key_env:
            key = os.environ.get(self._provider.api_key_env, "")
            if not key:
                raise ConfigError(
                    f"environment variable {self._provider.api_key_env} is not set")
        headers = {"Content-Type": "application/json"}
        return headers | {"Authorization": f"Bearer {key}"} if key else headers
