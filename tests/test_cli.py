"""Exit codes, global options and `sync --check`."""
import importlib
import json
import logging
import os
import pathlib
import subprocess
import sys

import pytest
from typer.testing import CliRunner

import servan
from servan import __version__
from servan.cli import entry_point
from servan.cli.app import app
from servan.logging_setup import configure_logging

runner = CliRunner()


def test_version():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_config_dir_option(cfg_dir, project, monkeypatch):
    monkeypatch.delenv("SERVAN_CONFIG_DIR", raising=False)
    result = runner.invoke(app, ["--config-dir", str(cfg_dir), "sync", "-p", str(project)])
    assert result.exit_code == 0, result.output
    payload = json.loads((project / "opencode.json").read_text())
    assert payload["model"] == "ollama/qwen3-coder:30b"


def test_sync_check_writes_nothing_and_exits_3_on_drift(cfg_dir, project):
    result = runner.invoke(app, ["sync", "-p", str(project), "--check"])
    assert result.exit_code == 3
    assert "drift" in result.output
    assert not (project / "opencode.json").exists()


def test_sync_check_passes_after_sync(cfg_dir, project):
    assert runner.invoke(app, ["sync", "-p", str(project)]).exit_code == 0
    result = runner.invoke(app, ["sync", "-p", str(project), "--check"])
    assert result.exit_code == 0, result.output
    assert "in sync" in result.output


def test_sync_check_detects_agent_drift(cfg_dir, project):
    assert runner.invoke(app, ["sync", "-p", str(project)]).exit_code == 0
    agent = project / ".opencode/agent/engineer.md"
    agent.write_text(agent.read_text().replace("qwen3-coder:30b", "stale-model:1"))
    result = runner.invoke(app, ["sync", "-p", str(project), "--check"])
    assert result.exit_code == 3
    assert "engineer.md" in result.output


def test_config_error_exits_2(tmp_path, monkeypatch):
    monkeypatch.setenv("SERVAN_CONFIG_DIR", str(tmp_path))
    result = runner.invoke(app, ["sync", "-p", str(tmp_path)])
    assert result.exit_code == 2
    assert "servan:" in result.output


@pytest.mark.parametrize("command", [["lint"], ["survey"], ["status"], ["sync"], ["check"]])
def test_project_folder_has_to_exist(tmp_path, monkeypatch, command):
    """A typo in a CI job should not report a clean result for a folder that is not there."""
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, [*command, "-p", "nope"])
    assert result.exit_code == 2 and "nope" in result.output
    assert not (tmp_path / "nope").exists()


def test_unexpected_error_exits_1(monkeypatch, capsys):
    def boom():
        raise RuntimeError("boom")

    monkeypatch.setattr(importlib.import_module("servan.cli.app"), "app", boom)
    with pytest.raises(SystemExit) as stop:
        entry_point()
    assert stop.value.code == 1
    assert "unexpected error" in capsys.readouterr().err


def test_unknown_log_level_does_not_stop_the_command(monkeypatch, tmp_path):
    monkeypatch.setenv("SERVAN_LOG_LEVEL", "verbose")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    logger = logging.getLogger("servan")
    monkeypatch.setattr(logger, "handlers", [])
    configure_logging(tmp_path)
    assert logger.level == logging.INFO
    for handler in logger.handlers:
        handler.close()


def test_reader_that_leaves_early_gets_no_traceback(tmp_path):
    """As in `servan --help | head -3`. Windows reports the closed pipe as an invalid argument."""
    source = str(pathlib.Path(servan.__file__).parents[1])
    process = subprocess.Popen(
        [sys.executable, "-c", "from servan.cli import entry_point; entry_point()", "--help"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": source, "XDG_STATE_HOME": str(tmp_path)})
    process.stdout.close()
    errors = process.stderr.read().decode()
    process.wait(timeout=60)
    assert errors == ""


def test_sync_does_not_write_when_any_part_of_the_config_is_wrong(cfg_dir, project):
    (project / ".servan.toml").write_text('profile = "test"\nstandards = ["nope"]\n')
    before = (project / ".opencode/agent/engineer.md").read_bytes()
    result = runner.invoke(app, ["sync", "-p", str(project)])
    assert result.exit_code == 2
    assert not (project / "opencode.json").exists()
    assert (project / ".opencode/agent/engineer.md").read_bytes() == before


def test_second_sync_updates_nothing(cfg_dir, project):
    assert "2 of 2 artifacts updated" in runner.invoke(app, ["sync", "-p", str(project)]).output
    assert "0 of 2 artifacts updated" in runner.invoke(app, ["sync", "-p", str(project)]).output
