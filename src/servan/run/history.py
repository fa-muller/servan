"""A line per finished task, so you can see what the loop costs and how often it fails."""
from __future__ import annotations

import json
from pathlib import Path

from ..abstractions import Clock
from .loop import TaskResult

HISTORY = Path(".servan/logs/runs.jsonl")


class RunHistory:
    def __init__(self, root: Path, clock: Clock) -> None:
        self._path = root / HISTORY
        self._clock = clock

    def add(self, result: TaskResult) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({
            "at": self._clock.now().isoformat(), "task": result.task.id,
            "passed": result.passed, "proven": result.proven, "attempts": result.attempts,
            "tokens_in": result.usage.tokens_in, "tokens_out": result.usage.tokens_out,
            "tokens_cached": result.usage.tokens_cached, "cost": result.usage.cost})
        with self._path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line + "\n")
