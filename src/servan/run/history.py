"""A line per finished task, so you can see what the loop costs and how often it fails."""
from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from ..abstractions import Clock
from .result import TaskResult


class RunRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    at: str
    task: str
    passed: bool
    proven: bool
    attempts: int
    tokens_in: int
    tokens_out: int
    tokens_cached: int
    cost: float


class RunHistory:
    def __init__(self, root: Path, clock: Clock) -> None:
        self._path = root / ".servan/logs/runs.jsonl"
        self._clock = clock

    def add(self, result: TaskResult) -> None:
        usage = result.usage
        record = RunRecord(at=self._clock.now().isoformat(), task=result.task.id,
                           passed=result.passed, proven=bool(result.proof),
                           attempts=result.attempts, tokens_in=usage.tokens_in,
                           tokens_out=usage.tokens_out, tokens_cached=usage.tokens_cached,
                           cost=usage.cost)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(record.model_dump_json() + "\n")
