"""Finds the confidential files of a project and prepares what each role may see."""
from __future__ import annotations

from pathlib import Path

from ..abstractions import ProcessRunner
from ..files import all_files, project_files, read_source
from ..governance import Access, AccessPolicy, Redactor, cells


class ConfidentialData:
    """Looks at every file on disk, because real data is usually ignored by git.

    Words from the other files of the project are public and stay unmasked. `unvetted` is a file
    that does not count as public, because it is the text that will be masked.
    """

    def __init__(self, root: Path, policy: AccessPolicy, runner: ProcessRunner,
                 unvetted: str | None = None) -> None:
        self._policy = policy
        self.files: tuple[str, ...] = ()
        if policy.confidential_patterns:
            self.files = tuple(rel for rel in all_files(root) if policy.is_confidential(rel))
        public = (rel for rel in (project_files(root, runner) if self.files else [])
                  if rel != unvetted and not policy.is_confidential(rel))
        columns = policy.identifying_columns
        self.redactor = Redactor(
            (cell for rel in self.files for cell in cells(rel, read_source(root / rel) or "",
                                                          columns)),
            (read_source(root / rel) or "" for rel in public), bool(columns))

    def access(self, role: str) -> Access:
        def may_read(rel: str) -> bool:
            return self._policy.may_read(role, rel)

        if self._policy.cleared(role):
            return Access(may_read, tuple(filter(may_read, self.files)))
        return Access(may_read, redactor=self.redactor)
