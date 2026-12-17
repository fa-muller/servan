"""Running external commands."""
import sys
import time

import pytest

from servan.errors import ProcessError
from servan.infrastructure import SubprocessRunner


def test_missing_executable_is_a_fail_loud_process_error():
    with pytest.raises(ProcessError, match="not found"):
        SubprocessRunner().run("definitely-not-a-real-exe-servan-e2e", "--version")


def test_runs_and_returns_stdout():
    out = SubprocessRunner().run(sys.executable, "-c", "print('ok')")
    assert out.strip() == "ok"


def test_nonzero_exit_raises_with_stderr():
    with pytest.raises(ProcessError, match="boom"):
        SubprocessRunner().run(sys.executable, "-c",
                               "import sys; sys.stderr.write('boom'); sys.exit(3)")


def test_stdin_reaches_the_command():
    out = SubprocessRunner().run(sys.executable, "-c", "print(input()[::-1])", stdin="abc\n")
    assert out.strip() == "cba"


def test_timeout_also_ends_grandchildren(tmp_path):
    marker = tmp_path / "late.txt"
    child = f"import time; time.sleep(3); open({str(marker)!r}, 'w').close()"
    parent = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])"
    with pytest.raises(ProcessError, match="did not finish within 1s"):
        SubprocessRunner().run(sys.executable, "-c", parent, timeout=1)
    time.sleep(3)
    assert not marker.exists()


def test_failure_keeps_both_streams():
    code = "import sys; print('out'); sys.stderr.write('err'); sys.exit(1)"
    with pytest.raises(ProcessError) as failure:
        SubprocessRunner().run(sys.executable, "-c", code)
    assert "out" in failure.value.output and "err" in failure.value.output

