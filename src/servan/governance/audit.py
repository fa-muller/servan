"""A line for every change servan refused."""
from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from ..abstractions import Clock
from .policy import Role


class Refusal(BaseModel):
    model_config = ConfigDict(frozen=True)

    at: str
    task: str
    role: Role
    path: str


class AuditLog:
    def __init__(self, root: Path, clock: Clock) -> None:
        self._path = root / ".servan/logs/refused.jsonl"
        self._clock = clock

    def refuse(self, task: str, role: Role, paths: list[str]) -> None:
        if not paths:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        at = self._clock.now().isoformat()
        with self._path.open("a", encoding="utf-8", newline="\n") as handle:
            for path in paths:
                refusal = Refusal(at=at, task=task, role=role, path=path)
                handle.write(refusal.model_dump_json() + "\n")
