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

# What cmd.exe expands, chains or redirects even inside an argument, and where it stops reading.
_CMD_SPECIAL = frozenset('&|<>^%"\r\n')


class SubprocessRunner:
    def run(self, *argv: str, cwd: Path | None = None, stdin: str = "",
            timeout: float | None = None) -> str:
        # npm installs .cmd shims on Windows, which CreateProcess cannot find by bare name.
        exe = shutil.which(argv[0])
        if exe is None:
            raise MissingToolError(f"`{argv[0]}` not found on PATH")
        if exe.lower().endswith((".cmd", ".bat")):
            _refuse_cmd_syntax(argv)
        command = " ".join(argv)
        try:
            # Bytes, because text pipes turn every newline of a prompt into CRLF on Windows.
            process = subprocess.Popen(
                [exe, *argv[1:]], cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, start_new_session=sys.platform != "win32")
        except OSError as exc:
            raise ProcessError(f"`{command}` failed to start: {exc}") from exc
        with process:
            try:
                out, err = process.communicate(stdin.encode(), timeout=timeout)
            except BaseException as exc:
                _kill_tree(process)
                if isinstance(exc, subprocess.TimeoutExpired):
                    raise ProcessError(f"`{command}` did not finish within {timeout:.0f}s",
                                       f"timed out after {timeout:.0f}s") from exc
                raise
        stdout, stderr = _text(out), _text(err)
        if process.returncode != 0:
            detail = stderr.strip() or stdout.strip()
            raise ProcessError(f"`{command}` failed ({process.returncode}): {detail}",
                               f"{stdout}\n{stderr}".strip())
        return stdout


def _refuse_cmd_syntax(argv: tuple[str, ...]) -> None:
    """A .cmd script gets its arguments through cmd.exe, which would run what follows an `&`."""
    for argument in argv[1:]:
        found = sorted(_CMD_SPECIAL.intersection(argument))
        if found:
            raise ProcessError(
                f"`{argv[0]}` is a .cmd script, and cmd.exe would interpret {found[0]!r} in one of "
                f"its arguments; install {argv[0]} as an .exe or remove the character")


def _text(raw: bytes) -> str:
    # Windows programs end their lines with CRLF, and every reader of the output expects LF.
    return raw.decode(errors="replace").replace("\r\n", "\n")


def _kill_tree(process: subprocess.Popen[bytes]) -> None:
    """Killing only the child would leave what it started running, agents included."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                       capture_output=True, check=False)
    else:
        os.killpg(process.pid, signal.SIGKILL)


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)
