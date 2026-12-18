"""Adding servan to an existing repository."""

import json

import pytest
from fakes import FixedClock
from typer.testing import CliRunner

from servan.cli.app import app
from servan.errors import ConfigError, MissingToolError, ProcessError
from servan.scaffold import InitService, PackagedTemplateSource, ScaffoldError
from servan.survey import SurveyCollector

TEMPLATE_FILES = PackagedTemplateSource().read_files()


class FakeGit:
    """Remembers core.hooksPath, and lets `bd init` overwrite it as the real one does."""

    def __init__(self, hooks_path=None):
        self.calls = []
        self.hooks_path = hooks_path

    def run(self, *argv, cwd=None, **_):
        self.calls.append(argv)
        match argv:
            case ("git", "config", "core.hooksPath"):
                if self.hooks_path is None:
                    raise ProcessError("unset")
                return self.hooks_path + "\n"
            case ("git", "config", "core.hooksPath", value):
                self.hooks_path = value
                return ""
            case ("bd", "init", "--skip-agents"):
                self.hooks_path = ".beads/hooks"
                return ""
            case ("git", "update-index", "--add", "--chmod=+x", "--", *_):
                return ""
        raise ProcessError(f"unexpected command: {argv}")


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "legacy"
    (root / ".git").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src/app.py").write_text("print('legacy')\n")
    (root / "AGENTS.md").write_text("# our own agent rules\n")
    (root / ".gitignore").write_text("*.pyc\n")
    return root


def service(runner):
    return InitService(PackagedTemplateSource(), runner,
                       SurveyCollector(runner, FixedClock()))


def lines(plan):
    return [action.line for action in plan]


def test_refuses_when_not_a_git_repo(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(ScaffoldError, match="git init"):
        service(FakeGit()).plan(plain)
    result = CliRunner().invoke(app, ["init", "-p", str(plain)])
    assert result.exit_code == 2


def test_copies_only_missing_and_never_overwrites(repo):
    runner = FakeGit()
    plan = service(runner).apply(repo)
    assert (repo / "AGENTS.md").read_text() == "# our own agent rules\n"
    assert ("bd", "init", "--skip-agents") in runner.calls
    assert (repo / "AGENTS.servan.md").read_bytes() == TEMPLATE_FILES["AGENTS.md"]
    gitignore = (repo / ".gitignore").read_text()
    assert gitignore.startswith("*.pyc\n") and "# --- servan ---" in gitignore
    template_lines = [line for line in TEMPLATE_FILES[".gitignore"].decode().splitlines()
                      if line.strip() and not line.startswith("#")]
    assert all(line in gitignore.splitlines() for line in template_lines)
    assert (repo / "wiki/index.md").is_file() and (repo / ".servan.toml").is_file()
    assert (repo / ".githooks/pre-commit").is_file()
    assert any(a.kind == "append" and a.path == ".gitignore" for a in plan)
    assert any(a.kind == "create" and a.path == "AGENTS.servan.md" for a in plan)


def test_second_run_changes_nothing(repo):
    runner = FakeGit()
    service(runner).apply(repo)
    (repo / ".beads").mkdir()
    snapshot = {p.relative_to(repo): p.read_bytes()
                for p in repo.rglob("*") if p.is_file()}
    calls_before = len(runner.calls)
    plan = service(runner).apply(repo)
    assert all(a.kind == "keep" for a in plan)
    assert len(runner.calls) == calls_before + 1
    assert {p.relative_to(repo): p.read_bytes()
            for p in repo.rglob("*") if p.is_file()} == snapshot


def test_dry_run_writes_nothing_and_matches_real_report(repo):
    dry = lines(service(FakeGit()).plan(repo))
    assert not (repo / "AGENTS.servan.md").exists()
    assert not (repo / "wiki").exists()
    real = lines(service(FakeGit()).apply(repo))
    assert dry == real


def test_bd_init_skipped_when_beads_exist(repo):
    (repo / ".beads").mkdir()
    runner = FakeGit()
    service(runner).apply(repo)
    assert all(argv[0] != "bd" for argv in runner.calls)


@pytest.mark.parametrize(("before", "after"), [(None, ".githooks"), ("custom", "custom")])
def test_bd_init_does_not_get_to_keep_the_hooks(repo, before, after):
    git = FakeGit(before)
    service(git).apply(repo)
    assert git.hooks_path == after


def test_gitignore_keeps_its_line_endings(repo):
    (repo / ".gitignore").write_bytes(b"*.pyc\r\nbuild/")
    service(FakeGit()).apply(repo)
    content = (repo / ".gitignore").read_bytes()
    assert content.startswith(b"*.pyc\r\nbuild/\r\n\r\n# --- servan ---\r\n")
    assert b"\n" not in content.replace(b"\r\n", b"")


def test_scan_also_runs_survey(repo):
    plan = service(FakeGit()).apply(repo, scan=True)
    assert (repo / "raw/survey/inventory.md").is_file()
    inventory = json.loads((repo / "raw/survey/inventory.json").read_text(encoding="utf-8"))
    assert inventory["file_tree"] == [".gitignore", "AGENTS.md", "src/app.py"]
    assert any("survey" in a.path for a in plan)


def test_new_hook_and_script_are_staged_as_executable(repo):
    runner = FakeGit()
    plan = service(runner).apply(repo)
    assert ("git", "update-index", "--add", "--chmod=+x", "--",
            ".githooks/pre-commit", "tools/wiki-status.sh") in runner.calls
    assert "create .githooks/pre-commit (staged as executable)" in lines(plan)
    again = FakeGit(".githooks")
    service(again).apply(repo)
    assert not any(argv[:2] == ("git", "update-index") for argv in again.calls)


def test_plan_names_the_hooks_that_stop_running(repo):
    (repo / ".git/hooks").mkdir()
    (repo / ".git/hooks/pre-commit").write_text("#!/bin/sh\n")
    (repo / ".git/hooks/pre-push.sample").write_text("#!/bin/sh\n")
    plan = lines(service(FakeGit()).plan(repo, with_ledger=False))
    assert plan[-1] == ("git core.hooksPath (set to .githooks; pre-commit in .git/hooks "
                        "will no longer run)")
    (repo / ".git/hooks/pre-commit").unlink()
    plan = lines(service(FakeGit()).plan(repo, with_ledger=False))
    assert plan[-1] == "git core.hooksPath (set to .githooks)"


@pytest.mark.parametrize("raw", ["*.pyc\n".encode("utf-16"), b"\xef\xbb\xbf*.pyc\n"])
def test_gitignore_in_another_encoding_stops_before_anything_is_written(repo, raw):
    (repo / ".gitignore").write_bytes(raw)
    with pytest.raises(ConfigError, match="UTF-8"):
        service(FakeGit()).apply(repo)
    assert not (repo / "wiki").exists() and (repo / ".gitignore").read_bytes() == raw


@pytest.mark.parametrize(("error", "hint"), [
    (MissingToolError("`bd` not found on PATH"), "install Beads"),
    (ProcessError("`bd init` failed (1): database is locked\nmore"), "database is locked")])
def test_a_failed_bd_init_says_what_went_wrong(repo, error, hint):
    class NoLedger(FakeGit):
        def run(self, *argv, cwd=None, **_):
            if argv[0] == "bd":
                raise error
            return super().run(*argv, cwd=cwd)

    with pytest.raises(ScaffoldError, match=hint) as failure:
        service(NoLedger()).apply(repo)
    assert "\n" not in str(failure.value) and "--no-bd" in str(failure.value)
