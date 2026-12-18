"""Finds the confidential files of a project and prepares what each role may see."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ..abstractions import ProcessRunner
from ..files import all_files, project_files, read_source
from ..governance import Access, AccessPolicy, Redactor, cells, column_values
from ..tasks import Task


class ConfidentialData:
    """Looks at every file on disk, because real data is usually ignored by git.

    Words from the other files of the project are public and stay unmasked. `unvetted` is a file
    that does not count as public, because it is the text that will be masked.
    """

    def __init__(self, root: Path, policy: AccessPolicy, runner: ProcessRunner,
                 unvetted: str | None = None) -> None:
        self._root = root
        self._policy = policy
        self.files: tuple[str, ...] = ()
        if policy.confidential_patterns:
            self.files = tuple(rel for rel in all_files(root) if policy.is_confidential(rel))
        self._public = tuple(rel for rel in (project_files(root, runner) if self.files else [])
                             if rel != unvetted and not policy.is_confidential(rel))
        columns = policy.identifying_columns
        self.redactor = Redactor(
            (cell for rel in self.files for cell in cells(rel, self._text(rel), columns)),
            map(self._text, self._public), bool(columns))

    def access(self, role: str) -> Access:
        def may_read(rel: str) -> bool:
            return self._policy.may_read(role, rel)

        if self._policy.cleared(role):
            return Access(may_read, tuple(filter(may_read, self.files)))
        return Access(may_read, redactor=self.redactor)

    def for_the_record(self, task: Task) -> Task:
        """The task as it may go into the wiki and the commits, which every role reads."""
        return replace(task, title=self.redactor.redact(task.title),
                       body=self.redactor.redact(task.body))

    def exposed(self) -> tuple[str, ...]:
        """Where public files name somebody from an identifying column, as `path:line`.

        The redactor leaves these values alone, because it takes the words of public files as
        known. A full name, a mail address, a phone number or an id counts. A single word does
        not: `Baker` in the code is rarely the customer.
        """
        columns = self._policy.identifying_columns
        if not columns:
            return ()
        people = Redactor((value for rel in self.files
                           for value in column_values(rel, self._text(rel), columns)), ())
        return tuple(f"{rel}:{number}" for rel in self._public
                     for number, line in enumerate(self._text(rel).splitlines(), 1)
                     if people.identifies(line))

    def _text(self, rel: str) -> str:
        return read_source(self._root / rel) or ""
