"""Decides when a session's context is too full. Acting on it is the daemon's job."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from ..config.warden_settings import WardenSettings
from .session import AgentSession


class WardenActionKind(StrEnum):
    CHECKPOINT = "checkpoint"
    REBOOT = "reboot"


@dataclass(frozen=True, slots=True)
class WardenAction:
    session: AgentSession
    kind: WardenActionKind
    reason: str


class ContextWarden:
    def __init__(self, settings: WardenSettings) -> None:
        self._settings = settings

    def evaluate(self, sessions: Iterable[AgentSession]) -> list[WardenAction]:
        """Idle sessions and sessions of unknown fill are left alone."""
        actions = []
        for session in sessions:
            if not session.busy or session.fill is None:
                continue
            if session.fill >= self._settings.hard:
                kind, limit = WardenActionKind.REBOOT, self._settings.hard
            elif session.fill >= self._settings.soft:
                kind, limit = WardenActionKind.CHECKPOINT, self._settings.soft
            else:
                continue
            actions.append(WardenAction(session, kind,
                                        f"context {session.fill:.0%} full, limit {limit:.0%}"))
        return actions
