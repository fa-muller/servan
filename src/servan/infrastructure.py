"""Real implementations of the protocols in `abstractions`."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from .errors import MissingToolError, ProcessError


class SubprocessRunner:
    def run(self, *argv: str, cwd: Path | None = None, stdin: str = "",
            timeout: float | None = None) -> str:
        # npm installs .cmd shims on Windows, which CreateProcess cannot find by bare name.
        exe = shutil.which(argv[0])
        if exe is None:
            raise MissingToolError(f"`{argv[0]}` not found on PATH")
        command = " ".join(argv)
        try:
            process = subprocess.Popen(
                [exe, *argv[1:]], cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
                start_new_session=sys.platform != "win32")
        except OSError as exc:
            raise ProcessError(f"`{command}` failed to start: {exc}") from exc
        with process:
            try:
                stdout, stderr = process.communicate(stdin, timeout=timeout)
            except BaseException as exc:
                _kill_tree(process)
                if isinstance(exc, subprocess.TimeoutExpired):
                    raise ProcessError(f"`{command}` did not finish within {timeout:.0f}s",
                                       f"timed out after {timeout:.0f}s") from exc
                raise
        if process.returncode != 0:
            detail = stderr.strip() or stdout.strip()
            raise ProcessError(f"`{command}` failed ({process.returncode}): {detail}",
                               f"{stdout}\n{stderr}".strip())
        return stdout


def _kill_tree(process: subprocess.Popen[str]) -> None:
    """Killing only the child would leave what it started running, agents included."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                       capture_output=True, check=False)
    else:
        os.killpg(process.pid, signal.SIGKILL)


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)
