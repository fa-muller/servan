"""Taking inventory of a repository."""
import json
import pathlib
from datetime import UTC, datetime

import pytest
from fakes import FixedClock
from typer.testing import CliRunner

from servan.cli.app import app
from servan.errors import ProcessError
from servan.infrastructure import SubprocessRunner
from servan.survey import SurveyCollector, SurveyReport


class FakeRunner:
    """Routes git argv to canned stdout; unknown commands fail like a missing repo."""

    def __init__(self, files: str, *, git_stats: bool = True):
        self._files = files
        self._git_stats = git_stats

    def run(self, *argv, cwd=None, **_):
        if argv[:2] == ("git", "ls-files"):
            return self._files.replace("\n", "\0")
        if not self._git_stats:
            raise ProcessError("git: no commits yet")
        if argv[1] == "log" and "--format=%ae" in argv:
            return "a@x.dev\nb@y.dev\na@x.dev\n"
        if argv[1] == "log":
            return "src/a.py\0src/b.py\0src/a.py\0"
        raise ProcessError(f"unexpected argv: {argv}")


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / "src/pkg").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / ".venv/junk").mkdir(parents=True)
    (root / "src/pkg/__init__.py").write_text("")
    (root / "src/pkg/__main__.py").write_text("print('hi')\n")
    (root / "src/pkg/core.py").write_text("# TODO: rethink\n" * 3 + "# FIXME: bug\n")
    (root / "tests/conftest.py").write_text("")
    (root / "tests/test_core.py").write_text("def test_x():\n    pass\n")
    (root / "README.md").write_text("# repo\n")
    (root / "big.bin").write_bytes(b"\0" * 2048)
    (root / ".venv/junk/ignored.py").write_text("junk\n")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "repo"\ndependencies = ["typer>=0.12", "pydantic[email]"]\n'
        '[project.scripts]\nrepo = "pkg.__main__:main"\n')
    (root / "package.json").write_text(json.dumps(
        {"name": "repo", "main": "dist/index.js",
         "dependencies": {"react": "^19"}, "devDependencies": {"vitest": "*"}}))
    return root


def collect(root, runner):
    return SurveyCollector(runner, FixedClock()).collect(root)


def test_collects_every_section_without_git(repo):
    runner = FakeRunner("src/pkg/__init__.py\nsrc/pkg/__main__.py\nsrc/pkg/core.py\n"
                        "tests/conftest.py\ntests/test_core.py\nREADME.md\nbig.bin\n"
                        "pyproject.toml\npackage.json\n", git_stats=False)
    report = collect(repo, runner)
    assert report.git is None
    assert "src/pkg/core.py" in report.file_tree
    assert all(len(pathlib.PurePosixPath(p).parts) <= 3 for p in report.file_tree)
    assert report.loc_by_extension[".py"] == 7
    assert report.manifests["pyproject.toml"] == ["pydantic", "typer"]
    assert report.manifests["package.json"] == ["react", "vitest"]
    assert any("repo" in e and "pyproject.toml" in e for e in report.entry_points)
    assert any("__main__.py" in e for e in report.entry_points)
    assert any("dist/index.js" in e for e in report.entry_points)
    assert report.test_dirs == ["tests"] and report.test_files == 1
    assert report.todos == 3 and report.fixmes == 1
    assert report.marker_files == {"src/pkg/core.py": 4}
    assert report.largest_files[0].path == "big.bin"
    assert report.largest_files[0].size == 2048
    assert len(report.largest_files) <= 10


def test_fallback_walker_skips_junk_dirs(repo):
    class NoGit:
        def run(self, *argv, cwd=None, **_):
            raise ProcessError("not a git repo")

    report = collect(repo, NoGit())
    assert report.git is None
    assert not any(".venv" in p for p in report.file_tree)
    assert "src/pkg/core.py" in report.file_tree


def test_manifest_parsers_cover_requirements_cargo_go(repo):
    (repo / "requirements.txt").write_text(
        "flask>=3\n# comment\n-r other.txt\n  # indented\n  -e ./local\n\nrequests  # why\n")
    (repo / "Cargo.toml").write_text('[dependencies]\nserde = "1"\ntokio = { version = "1" }\n')
    (repo / "go.mod").write_text("module example.com/x\n\nrequire github.com/a/b v1.2.3\n\n"
                                 "require (\n\tgithub.com/c/d v2.0.0\n)\n")
    report = collect(repo, FakeRunner("requirements.txt\nCargo.toml\ngo.mod\n",
                                      git_stats=False))
    assert report.manifests["requirements.txt"] == ["flask", "requests"]
    assert report.manifests["Cargo.toml"] == ["serde", "tokio"]
    assert report.manifests["go.mod"] == ["github.com/a/b", "github.com/c/d"]


@pytest.mark.parametrize(("name", "text"), [
    ("package.json", "{ // comment\n}"), ("package.json", "[]"),
    ("pyproject.toml", "not toml"), ("Cargo.toml", "= broken")])
def test_broken_manifest_does_not_stop_the_survey(repo, name, text):
    (repo / name).write_text(text)
    report = collect(repo, FakeRunner(f"{name}\n", git_stats=False))
    assert report.manifests[name] == ["(could not be parsed)"]


def test_survey_of_a_dirty_repo_with_unusual_names(tmp_path):
    git = SubprocessRunner()
    git.run("git", "init", cwd=tmp_path)
    (tmp_path / "gone.py").write_text("x\n")
    (tmp_path / "café notes.md").write_text("x\n")
    git.run("git", "add", "-A", cwd=tmp_path)
    (tmp_path / "gone.py").unlink()
    report = collect(tmp_path, git)
    assert report.file_tree == ["café notes.md"]
    assert report.git is None


def test_git_stats_parsed_and_capped(repo):
    (repo / "src/a.py").write_text("a\n")
    (repo / "src/b.py").write_text("b\n")
    report = collect(repo, FakeRunner("src/a.py\nsrc/b.py\n"))
    assert report.git is not None
    assert report.git.commits == 3 and report.git.contributors == 2
    assert report.git.top_changed == ["src/a.py", "src/b.py"]


def test_rerun_in_the_project_differs_only_in_timestamp(repo):
    runner = SubprocessRunner()
    collector = SurveyCollector(runner, FixedClock())
    out = repo / "raw/survey"
    collector.write(collector.collect(repo), out)
    md1 = (out / "inventory.md").read_text()
    json1 = (out / "inventory.json").read_bytes()
    assert "raw/survey/inventory.md" not in md1
    later = SurveyCollector(runner, FixedClock(datetime(2026, 8, 9, 9, 30, tzinfo=UTC)))
    later.write(later.collect(repo), out)
    md2 = (out / "inventory.md").read_text()
    assert md1 != md2
    assert [line for line in md1.splitlines() if line not in md2.splitlines()] == \
        ["_Generated: 2026-08-07T08:57:00+00:00_"]
    assert (out / "inventory.json").read_bytes() == json1
    SurveyReport.model_validate_json(json1)


def test_cli_writes_both_files(repo):
    result = CliRunner().invoke(app, ["survey", "-p", str(repo)])
    assert result.exit_code == 0, result.output
    assert (repo / "raw/survey/inventory.md").is_file()
    assert (repo / "raw/survey/inventory.json").is_file()


def test_another_output_folder_is_left_out_when_it_is_named(repo):
    collector = SurveyCollector(SubprocessRunner(), FixedClock())
    out = repo / "docs/inventory"
    collector.write(collector.collect(repo, out), out)
    first = (out / "inventory.json").read_bytes()
    collector.write(collector.collect(repo, pathlib.Path("docs/inventory")), out)
    assert (out / "inventory.json").read_bytes() == first
    assert "docs/inventory/inventory.md" in collector.collect(repo).file_tree


def test_runs_on_servan_itself():
    root = pathlib.Path(__file__).resolve().parents[1]
    report = SurveyCollector(SubprocessRunner(), FixedClock()).collect(root)
    assert "typer" in report.manifests["pyproject.toml"]
    assert "servan [project.scripts] (pyproject.toml)" in report.entry_points
    assert report.git is not None and report.git.commits > 0
