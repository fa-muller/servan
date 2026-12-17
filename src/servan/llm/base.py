"""A model that answers one request at a time."""
from __future__ import annotations

import abc
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from ..errors import ServanError
from .usage import Usage


class LlmError(ServanError):
    """The model server is unreachable or answered with an error."""


class Message(BaseModel):
    model_config = ConfigDict(frozen=True)

    role: Literal["system", "user", "assistant"]
    content: str


class Completion(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    text: str
    usage: Usage = Usage()
    truncated: bool = False


class ChatModel(abc.ABC):
    name: str

    @abc.abstractmethod
    def complete(self, messages: Sequence[Message], max_tokens: int,
                 temperature: float | None = None) -> Completion:
        """Without a temperature the server's default applies."""
