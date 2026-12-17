"""Logging goes to a file only; stdout and stderr belong to the CLI."""
from __future__ import annotations

import logging
import logging.handlers
import os
import pathlib

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s :: %(message)s"


def configure_logging(project_root: pathlib.Path) -> None:
    root = logging.getLogger("servan")
    root.setLevel(os.environ.get("SERVAN_LOG_LEVEL", "INFO").upper())
    root.propagate = False
    if root.handlers:
        return
    if (project_root / ".servan").exists():
        log_dir = project_root / ".servan" / "logs"
    else:
        state = os.environ.get("XDG_STATE_HOME", pathlib.Path.home() / ".local/state")
        log_dir = pathlib.Path(state) / "servan"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        log_dir / "servan.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter(_FORMAT))
    root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"servan.{name}")
