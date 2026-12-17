"""Creating a project."""
import importlib.resources
import os
import pathlib
import stat

import pytest
from fakes import RecordingRunner

from servan.scaffold import PackagedTemplateSource, ScaffoldError, ScaffoldService

TEMPLATE = importlib.resources.files("servan").joinpath("template")
BD_INIT = ("bd", "init", "--skip-agents")
SET_HOOKS = ("git", "config", "core.hooksPath", ".githooks")


@pytest.fixture
def runner():
    return RecordingRunner()


@pytest.fixture
def service(runner):
    return ScaffoldService(PackagedTemplateSource(), runner)


def test_creates_tree(tmp_path, service, runner):
    target = tmp_path / "proj"
    assert service.create(target) == target
    expected = {p.relative_to(TEMPLATE) for p in TEMPLATE.rglob("*")}
    actual = {p.relative_to(target) for p in target.rglob("*")}
    assert actual == expected
    assert runner.commands == [
        ("git", "init"), BD_INIT, SET_HOOKS, ("git", "add", "-A"),
        ("git", "commit", "-m", "[init] servan scaffold")]
    assert all(cwd == target for _, cwd in runner.calls)


def test_refuses_non_empty(tmp_path, service, runner):
    target = tmp_path / "proj"
    target.mkdir()
    (target / "keep.txt").write_text("precious")
    with pytest.raises(ScaffoldError, match="not empty"):
        service.create(target)
    assert runner.calls == []
    assert (target / "keep.txt").read_text() == "precious"


def test_allows_empty_existing_dir(tmp_path, service):
    target = tmp_path / "proj"
    target.mkdir()
    service.create(target)
    assert (target / "AGENTS.md").is_file()


def test_hooks_and_tools_are_executable(tmp_path, service):
    target = service.create(tmp_path / "proj")
    hook = target / ".githooks" / "pre-commit"
    tool = target / "tools" / "wiki-status.sh"
    assert hook.is_file() and tool.is_file()
    if os.name == "posix":
        assert hook.stat().st_mode & stat.S_IXUSR
        assert tool.stat().st_mode & stat.S_IXUSR


def test_no_bd_flag(tmp_path, service, runner):
    service.create(tmp_path / "proj", with_ledger=False)
    assert all(argv[0] != "bd" for argv, _ in runner.calls)


def test_works_from_any_cwd(tmp_path, monkeypatch, service, runner):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    target = service.create(pathlib.Path("proj"))
    assert target == elsewhere / "proj"
    assert (target / "AGENTS.md").is_file()
    assert all(cwd == target for _, cwd in runner.calls)
