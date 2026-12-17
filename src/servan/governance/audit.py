"""Evidence: what servan refused, and what it sent to which model."""
from __future__ import annotations

from pathlib import Path
from threading import Lock

from pydantic import BaseModel, ConfigDict

from ..abstractions import Clock
from ..config.provider import Zone


class Refusal(BaseModel):
    """A write that was undone."""
    model_config = ConfigDict(frozen=True)

    at: str
    task: str
    role: str
    path: str
    reason: str


class Disclosure(BaseModel):
    """A request to a model. `masked` counts confidential values that were removed from it."""
    model_config = ConfigDict(frozen=True)

    at: str
    task: str
    role: str
    model: str
    provider: str
    zone: Zone
    files: tuple[str, ...]
    masked: int


class AuditLog:
    """Appends to .servan/logs in the project."""

    def __init__(self, root: Path, clock: Clock) -> None:
        self._folder = root / ".servan/logs"
        self._clock = clock
        self._writing = Lock()  # council members are asked at the same time

    def refuse(self, task: str, role: str, paths: list[str], reason: str) -> None:
        for path in paths:
            self._append("refused.jsonl", Refusal(at=self._now(), task=task, role=role, path=path,
                                                  reason=reason))

    def sent(self, task: str, role: str, model: str, provider: str, zone: Zone,
             files: tuple[str, ...], masked: int) -> None:
        self._append("sent.jsonl", Disclosure(
            at=self._now(), task=task, role=role, model=model, provider=provider, zone=zone,
            files=files, masked=masked))

    def _now(self) -> str:
        return self._clock.now().isoformat()

    def _append(self, name: str, entry: BaseModel) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        path = self._folder / name
        with self._writing, path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(entry.model_dump_json() + "\n")
