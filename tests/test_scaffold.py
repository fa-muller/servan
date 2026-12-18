"""Creating a project."""
import importlib.resources
import os
import pathlib
import stat

import pytest
from fakes import RecordingRunner

from servan.errors import MissingToolError, ProcessError
from servan.infrastructure import SubprocessRunner
from servan.scaffold import PackagedTemplateSource, ScaffoldError, ScaffoldService, TemplateSource

TEMPLATE = importlib.resources.files("servan").joinpath("template")
CAN_COMMIT = ("git", "var", "GIT_COMMITTER_IDENT")
HAS_BD = ("bd", "--version")
BD_INIT = ("bd", "init", "--skip-agents")
SET_HOOKS = ("git", "config", "core.hooksPath", ".githooks")
MARK_EXECUTABLE = ("git", "update-index", "--add", "--chmod=+x", "--",
                   ".githooks/pre-commit", "tools/wiki-status.sh")


class FailingRunner(RecordingRunner):
    """Fails the first command that starts with `argv`."""

    def __init__(self, argv, error):
        super().__init__()
        self._argv, self._error = argv, error

    def run(self, *argv, cwd=None, **_):
        super().run(*argv, cwd=cwd)
        if argv[:len(self._argv)] == self._argv:
            raise self._error
        return ""


class FixedTemplate(TemplateSource):
    def __init__(self, files):
        self._files = files

    def read_files(self):
        return self._files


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
        CAN_COMMIT, HAS_BD, ("git", "init"), BD_INIT, SET_HOOKS, ("git", "add", "-A"),
        MARK_EXECUTABLE, ("git", "commit", "-m", "[init] servan scaffold")]
    assert all(cwd == target for _, cwd in runner.calls[2:])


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


def test_hook_and_script_are_committed_as_executable_on_every_platform(tmp_path, monkeypatch):
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "test@example.com")
    git = SubprocessRunner()
    target = ScaffoldService(PackagedTemplateSource(), git).create(
        tmp_path / "proj", with_ledger=False)
    modes = {line.split("\t")[1]: line.split()[0] for line in
             git.run("git", "ls-tree", "-r", "HEAD", ".githooks", "tools", cwd=target).splitlines()}
    assert modes == {".githooks/pre-commit": "100755", "tools/wiki-status.sh": "100755"}
    assert git.run("git", "status", "--porcelain", cwd=target) == ""
    if os.name == "posix":
        assert (target / ".githooks/pre-commit").stat().st_mode & stat.S_IXUSR


def test_text_files_get_unix_line_ends_whatever_the_checkout_of_servan_had(tmp_path, runner):
    png = b"\x89PNG\r\n\x1a\n\x00"
    source = FixedTemplate({"wiki/page.md": b"one\r\ntwo\r\n", "logo.png": png})
    target = ScaffoldService(source, runner).create(tmp_path / "proj")
    assert (target / "wiki/page.md").read_bytes() == b"one\ntwo\n"
    assert (target / "logo.png").read_bytes() == png


def test_a_file_as_target_is_refused(tmp_path, service, runner):
    target = tmp_path / "notes.txt"
    target.write_text("precious")
    with pytest.raises(ScaffoldError, match="is a file"):
        service.create(target)
    assert runner.calls == [] and target.read_text() == "precious"


@pytest.mark.parametrize(("argv", "error", "hint"), [
    (CAN_COMMIT, ProcessError("`git var` failed (128): Committer identity unknown\n\n*** Please"),
     "user.name"),
    (CAN_COMMIT, MissingToolError("`git` not found on PATH"), "install git"),
    (HAS_BD, MissingToolError("`bd` not found on PATH"), "--no-bd")])
def test_nothing_is_written_when_a_tool_is_not_ready(tmp_path, argv, error, hint):
    target = tmp_path / "proj"
    with pytest.raises(ScaffoldError, match=hint) as failure:
        ScaffoldService(PackagedTemplateSource(), FailingRunner(argv, error)).create(target)
    assert "\n" not in str(failure.value) and not target.exists()


def test_a_git_step_that_fails_later_says_where_the_project_is(tmp_path):
    runner = FailingRunner(("git", "commit"),
                           ProcessError("`git commit` failed (1): hook said no\nmore"))
    with pytest.raises(ScaffoldError, match="hook said no") as failure:
        ScaffoldService(PackagedTemplateSource(), runner).create(tmp_path / "proj")
    message = str(failure.value)
    assert "\n" not in message and str(tmp_path / "proj") in message and "git commit" in message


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
    assert all(cwd == target for _, cwd in runner.calls[2:])
