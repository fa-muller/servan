"""A unit of work for the loop."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from .. import frontmatter
from ..errors import ConfigError, first_error
from ..ledger.task_record import TaskRecord

DEFAULT_ROLE = "engineer"
ROLE_LABEL = "role:"


class _Head(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str = DEFAULT_ROLE
    check: str | None = None


@dataclass(frozen=True, slots=True)
class Task:
    """`role` is the member of the team that implements it. `check` replaces the project's check."""
    id: str
    title: str
    body: str
    role: str = DEFAULT_ROLE
    check: str | None = None

    @property
    def slug(self) -> str:
        """The id as part of a file name or a branch name. A task file may be called anything."""
        name = re.sub(r"[^\w.-]+", "-", self.id)
        return re.sub(r"\.{2,}", ".", name).strip(".-") or "task"

    @classmethod
    def from_record(cls, record: TaskRecord) -> Task:
        """The label `role:data-engineer` assigns a role, the metadata key `check` a check."""
        parts = [record.description]
        if record.acceptance_criteria:
            parts.append(f"Acceptance criteria:\n{record.acceptance_criteria}")
        roles = [label.removeprefix(ROLE_LABEL) for label in record.labels
                 if label.startswith(ROLE_LABEL)]
        if len(roles) > 1:
            raise ConfigError(f"task {record.id} has more than one role label: {', '.join(roles)}")
        return cls(record.id, record.title, "\n\n".join(part for part in parts if part),
                   roles[0] if roles else DEFAULT_ROLE,
                   str(record.metadata["check"]) if "check" in record.metadata else None)

    @classmethod
    def from_file(cls, path: Path) -> Task:
        """Markdown, with `role` and `check` in optional frontmatter."""
        try:
            # Editors on Windows put a byte order mark first, which would hide the opening line.
            text = path.read_text(encoding="utf-8-sig").strip()
        except UnicodeDecodeError as exc:
            raise ConfigError(f"{path} is not UTF-8; save it as UTF-8 and run again") from exc
        try:
            document = frontmatter.split(text)
            head = _Head.model_validate(document.fields())
        except frontmatter.FrontmatterError as exc:
            raise ConfigError(f"{path}: invalid frontmatter: {exc}") from exc
        except ValidationError as exc:
            raise ConfigError(f"{path}: invalid frontmatter: {first_error(exc)}") from exc
        body = document.body.strip()
        title = body.partition("\n")[0].lstrip("# ").strip() if body else path.stem
        return cls(path.stem, title, body, head.role, head.check)
