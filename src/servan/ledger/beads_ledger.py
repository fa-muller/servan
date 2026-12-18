"""TaskLedger on top of the `bd` CLI (github.com/gastownhall/beads)."""
from __future__ import annotations

import pathlib

from pydantic import TypeAdapter, ValidationError

from ..abstractions import ProcessRunner
from ..errors import MissingToolError, ProcessError
from .base import LedgerError, TaskLedger
from .task_record import TaskRecord

_RECORDS = TypeAdapter(list[TaskRecord])


class BeadsLedger(TaskLedger):
    def __init__(self, root: pathlib.Path, runner: ProcessRunner) -> None:
        self._root = root
        self._runner = runner

    def tasks(self) -> list[TaskRecord]:
        # bd hides closed tasks and stops at 50 rows unless told otherwise.
        return self._query("list", "--all", "--limit", "0")

    def ready(self) -> list[TaskRecord]:
        return self._query("ready", "--limit", "0")

    def claim(self, task_id: str) -> None:
        self._bd("update", task_id, "--claim")

    def release(self, task_id: str) -> None:
        self._bd("update", task_id, "--status", "open", "--assignee", "")

    def close(self, task_id: str, reason: str) -> None:
        # On stdin, where neither a shell nor a .cmd shim of bd gets to interpret the text.
        self._bd("close", task_id, "--reason-file", "-", stdin=reason)

    def block(self, task_id: str, note: str) -> None:
        self._bd("update", task_id, "--status", "blocked", "--append-notes", note)

    def annotate(self, task_id: str, note: str) -> None:
        self._bd("update", task_id, "--append-notes", note)

    def _query(self, *args: str) -> list[TaskRecord]:
        output = self._bd(*args)
        if not output.strip():
            return []
        try:
            return _RECORDS.validate_json(output)
        except ValidationError as exc:
            raise LedgerError(f"unexpected output from `bd {' '.join(args)} --json`: "
                              f"{exc.errors()[0]['msg']}") from exc

    def _bd(self, *args: str, stdin: str = "") -> str:
        try:
            return self._runner.run("bd", *args, "--json", cwd=self._root, stdin=stdin)
        except MissingToolError as exc:
            raise LedgerError("`bd` not found; install Beads "
                              "(github.com/gastownhall/beads)") from exc
        except ProcessError as exc:
            # bd follows its error with several lines of hints.
            raise LedgerError(str(exc).strip().partition("\n")[0]) from exc
