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


def test_stdin_reaches_the_command_byte_for_byte():
    code = "import sys; sys.stdout.write(repr(sys.stdin.buffer.read()))"
    out = SubprocessRunner().run(sys.executable, "-c", code, stdin="a\nb\u00e9\n")
    assert out == repr("a\nb\u00e9\n".encode())


def test_output_is_utf8_with_unix_line_ends():
    code = "import sys; sys.stdout.buffer.write('\u00e9\\r\\nb\\rc\\n'.encode())"
    assert SubprocessRunner().run(sys.executable, "-c", code) == "\u00e9\nb\rc\n"


@pytest.mark.parametrize("argument", ["done&echo.>injected.txt", "100%USERNAME%",
                                      "first line\nsecond line", 'say "hello"'])
def test_arguments_cmd_would_interpret_never_reach_a_cmd_script(tmp_path, monkeypatch, argument):
    script = tmp_path / "tool.cmd"
    script.write_text("@echo off\necho ran>ran.txt\n")
    script.chmod(0o755)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ProcessError, match=r"cmd\.exe") as refusal:
        SubprocessRunner().run(str(script), "--reason", argument)
    assert "\n" not in str(refusal.value)
    assert not (tmp_path / "ran.txt").exists() and not (tmp_path / "injected.txt").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="cmd scripts run on Windows only")
def test_a_cmd_script_still_gets_plain_arguments_and_stdin(tmp_path):
    script = tmp_path / "tool.cmd"
    script.write_text("@echo off\necho %*\nmore\n")
    out = SubprocessRunner().run(str(script), "run", "--model", "ollama/qwen3:30b", stdin="hello")
    assert "run --model ollama/qwen3:30b" in out and "hello" in out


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

