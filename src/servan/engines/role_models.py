"""Which model answers for which role."""
from __future__ import annotations

import abc
from dataclasses import dataclass

from ..config.provider import Zone
from ..llm import ChatModel


@dataclass(frozen=True, slots=True)
class RoleModel:
    chat: ChatModel
    window: int
    provider: str
    zone: Zone


class RoleModels(abc.ABC):
    @abc.abstractmethod
    def for_role(self, role: str) -> RoleModel: ...
