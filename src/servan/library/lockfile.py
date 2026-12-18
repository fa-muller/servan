"""Records what servan installed into a project, with content hashes."""
from __future__ import annotations

import hashlib
import json
import pathlib

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..errors import ConfigError, first_error
from ..files import write_text
from .item_kind import ItemKind

LOCK_PATH = pathlib.Path(".servan/library.lock.json")


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def folder_hash(folder: pathlib.Path) -> str:
    """Hash of every relative path and its content, the same on every platform."""
    files = {path.relative_to(folder).as_posix(): path
             for path in folder.rglob("*") if path.is_file()}
    digest = hashlib.sha256()
    # By the parts of the name, because paths themselves sort without case on Windows.
    for rel in sorted(files, key=lambda name: name.split("/")):
        digest.update(rel.encode())
        digest.update(b"\0")
        digest.update(_without_crlf(files[rel].read_bytes()))
        digest.update(b"\0")
    return digest.hexdigest()


def _without_crlf(content: bytes) -> bytes:
    """Text as git stores it, so that a checkout with other line endings is not an edit."""
    try:
        content.decode()
    except UnicodeDecodeError:
        return content
    return content if b"\0" in content else content.replace(b"\r\n", b"\n")


class LockEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: ItemKind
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
            raise ConfigError(f"{path}: {first_error(exc)}; delete the file and run "
                              "`servan sync --force` to install again") from exc

    def save(self, root: pathlib.Path) -> None:
        payload = {"schema": self.version,
                   "installs": {key: entry.model_dump()
                                for key, entry in sorted(self.installs.items())}}
        write_text(root / LOCK_PATH, json.dumps(payload, indent=2) + "\n")
