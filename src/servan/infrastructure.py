"""Real implementations of the protocols in `abstractions`."""
from __future__ import annotations

import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from .errors import MissingToolError, ProcessError


class SubprocessRunner:
    def run(self, *argv: str, cwd: Path | None = None) -> str:
        # npm installs .cmd shims on Windows, which CreateProcess cannot find by bare name.
        exe = shutil.which(argv[0])
        if exe is None:
            raise MissingToolError(f"`{argv[0]}` not found on PATH")
        command = " ".join(argv)
        try:
            result = subprocess.run([exe, *argv[1:]], cwd=cwd, capture_output=True,
                                    encoding="utf-8", errors="replace", check=False)
        except OSError as exc:
            raise ProcessError(f"`{command}` failed to start: {exc}") from exc
        if result.returncode != 0:
            detail = result.stderr.strip() or result.stdout.strip()
            raise ProcessError(f"`{command}` failed ({result.returncode}): {detail}")
        return result.stdout


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)
