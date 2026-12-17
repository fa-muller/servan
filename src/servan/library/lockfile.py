"""Records what servan installed into a project, with content hashes."""
from __future__ import annotations

import hashlib
import json
import pathlib

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..errors import ConfigError
from ..files import write_text

LOCK_PATH = pathlib.Path(".servan/library.lock.json")


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def folder_hash(folder: pathlib.Path) -> str:
    """Hash of every relative path and its bytes, independent of listing order."""
    digest = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(folder).as_posix().encode())
            digest.update(b"\0")
            digest.update(path.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()


class LockEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: str
    source: str
    date: str
    sha256: str


class LibraryLock(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    version: int = Field(default=1, alias="schema")
    installs: dict[str, LockEntry] = {}

    @classmethod
    def load(cls, root: pathlib.Path) -> LibraryLock:
        path = root / LOCK_PATH
        if not path.exists():
            return cls()
        try:
            return cls.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            raise ConfigError(f"invalid {path}: {exc}") from exc

    def save(self, root: pathlib.Path) -> None:
        payload = {"schema": self.version,
                   "installs": {key: entry.model_dump()
                                for key, entry in sorted(self.installs.items())}}
        write_text(root / LOCK_PATH, json.dumps(payload, indent=2) + "\n")
