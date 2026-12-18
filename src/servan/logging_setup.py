"""Logging goes to a file only; stdout and stderr belong to the CLI."""
from __future__ import annotations

import logging
import logging.handlers
import os
import pathlib

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s :: %(message)s"


def configure_logging(project_root: pathlib.Path) -> None:
    root = logging.getLogger("servan")
    level = logging.getLevelNamesMapping().get(os.environ.get("SERVAN_LOG_LEVEL", "").upper())
    root.setLevel(level or logging.INFO)  # a typo in the variable should not stop every command
    root.propagate = False
    if root.handlers:
        return
    path = log_file(project_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        path, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter(_FORMAT))
    root.addHandler(handler)


def log_file(project_root: pathlib.Path) -> pathlib.Path:
    """In the project if servan is set up there, otherwise with the user's other state."""
    if (project_root / ".servan").exists():
        return project_root / ".servan" / "logs" / "servan.log"
    state = os.environ.get("XDG_STATE_HOME", pathlib.Path.home() / ".local/state")
    return pathlib.Path(state) / "servan" / "servan.log"


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"servan.{name}")
