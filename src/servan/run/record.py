"""Documents a finished task from what the loop has seen. No model writes any of it."""
from __future__ import annotations

import abc
import json
import re

from ..abstractions import Clock
from ..context import definitions
from ..tasks import Task
from .workspace import Workspace

INDEX = "wiki/tasks/index.md"


class TaskRecorder(abc.ABC):
    @abc.abstractmethod
    def record(self, workspace: Workspace, task: Task, since: str, proof: tuple[str, ...],
               attempts: int, models: tuple[str, ...], refused: tuple[str, ...],
               revised: tuple[str, ...]) -> None:
        """Add documentation to the worktree. It is committed together with the change."""


class WikiRecorder(TaskRecorder):
    """One page per task in wiki/tasks, listed in an index the wiki links to."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def record(self, workspace: Workspace, task: Task, since: str, proof: tuple[str, ...],
               attempts: int, models: tuple[str, ...], refused: tuple[str, ...],
               revised: tuple[str, ...]) -> None:
        if not (workspace.path / "wiki").is_dir():
            return
        date = f"{self._clock.now():%Y-%m-%d}"
        changes = [line for rel in workspace.changed_since(since)
                   for line in _changes(workspace, rel, since)]
        lines = ["---", "type: task-record", f"title: {json.dumps(task.title, ensure_ascii=False)}",
                 f"timestamp: {date}", "status: current", "---", "", f"# {task.title}", "",
                 f"Task `{task.id}`, finished on {date} by servan with {', '.join(models)} in "
                 f"{attempts} attempt(s).", "", "## Request", "", *_quoted(task.body), "",
                 "## Changes", "", *changes, "", "## Proof", ""]
        lines += (["These failed before the work and pass now:", "",
                   *(f"- `{test}`" for test in proof)] if proof
                  else ["No test failed before the work, so only the existing checks back it."])
        if revised:
            lines += ["", "## Revised tests", "", "The tester wrote these for the task and "
                      "corrected or dropped them after several failed attempts. Look at them "
                      "first:", "", *(f"- `{test}`" for test in revised)]
        if refused:
            lines += ["", "## Refused", "", "servan undid writes to files the role may not change:",
                      "", *(f"- `{rel}`" for rel in refused)]
        name = re.sub(r"[^\w.-]+", "-", task.id)
        workspace.write(f"wiki/tasks/{name}.md", "\n".join(lines) + "\n")
        self._list(workspace, name, task.title, date)

    @staticmethod
    def _list(workspace: Workspace, name: str, title: str, date: str) -> None:
        current = workspace.read(INDEX) or (
            f"---\ntype: overview\ntitle: Finished tasks\ntimestamp: {date}\nstatus: current\n---\n"
            "\n# Finished tasks\n\nWritten by `servan run`, newest last.\n\n")
        entry = f"- [{title}]({name}.md), {date}\n"
        if f"]({name}.md)" not in current:
            workspace.write(INDEX, current + entry)


def _changes(workspace: Workspace, rel: str, since: str) -> list[str]:
    """A line per file, with the public Python names that came or went."""
    old, new = workspace.read_at(since, rel), workspace.read(rel)
    verb = "new" if old is None else "removed" if new is None else "changed"
    before, after = definitions(rel, old or ""), definitions(rel, new or "")
    notes = [f"{label} {', '.join(f'`{name}`' for name in sorted(names))}"
             for label, names in (("adds", after - before), ("removes", before - after)) if names]
    return [f"- `{rel}` ({verb})" + (f": {'; '.join(notes)}" if notes else "")]


def _quoted(text: str) -> list[str]:
    """As a quote, so that headings and links of the request do not become the page's own."""
    return [f"> {line}".rstrip() for line in text.splitlines()]
