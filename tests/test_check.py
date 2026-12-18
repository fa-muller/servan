"""Machine-checkable standards."""
import pathlib

import pytest
from typer.testing import CliRunner

from servan.check import CheckService, check_tooling
from servan.cli.app import app
from servan.config import ConfigError, ConfigLoader, StandardsLoader
from servan.infrastructure import SubprocessRunner
from servan.rendering.standards_renderer import render_standards_md

STANDARD = """\
schema = 1
name = "python"
[forbidden]
literals = ["print("]
include = ["*.py"]
exclude_paths = ["src/*/cli/*", "tests/*"]
[tooling]
lockfile = "uv.lock"
linter = "ruff"
"""


@pytest.fixture
def cfg_dir(tmp_path):
    d = tmp_path / "cfg"
    (d / "standards").mkdir(parents=True)
    (d / "standards" / "python.toml").write_text(STANDARD)
    return d


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    (root / "src/pkg/config").mkdir(parents=True)
    (root / "src/pkg/cli").mkdir(parents=True)
    (root / ".servan.toml").write_text('standards = ["python"]\n')
    (root / "uv.lock").write_text("lock\n")
    (root / "pyproject.toml").write_text("[tool.ruff]\n")
    return root


def check(cfg_dir, project):
    service = CheckService(ConfigLoader(cfg_dir), StandardsLoader(cfg_dir / "standards"),
                           SubprocessRunner())
    return service.check(project)


def test_forbidden_literal_flagged_only_outside_excludes(cfg_dir, project):
    (project / "src/pkg/config/c.py").write_text("x = 1\nprint('debug')\n")
    (project / "src/pkg/cli/c.py").write_text("print('ui is allowed')\n")
    (project / "README.md").write_text("mention print('x') in prose\n")
    findings = check(cfg_dir, project)
    assert [f.path.name for f in findings] == ["c.py"]
    assert findings[0].rule == "forbidden-literal" and "line 2" in findings[0].message
    assert "print(" in findings[0].message


def test_the_standards_md_that_sync_wrote_is_not_checked_against_itself(cfg_dir, project):
    (cfg_dir / "standards" / "python.toml").write_text(
        'schema = 1\n[forbidden]\nliterals = ["print("]\n')
    standard = StandardsLoader(cfg_dir / "standards").load("python")
    (project / "STANDARDS.md").write_text(render_standards_md(standard, ("python",)))
    (project / "notes.md").write_text("call print(x) here\n")
    assert [f.path.name for f in check(cfg_dir, project)] == ["notes.md"]


def test_gitignored_files_are_not_checked(cfg_dir, project):
    SubprocessRunner().run("git", "init", cwd=project)
    (project / ".gitignore").write_text("generated/\n")
    (project / "generated").mkdir()
    (project / "generated/c.py").write_text("print('x')\n")
    assert check(cfg_dir, project) == []


def test_tooling_presence_lockfile_and_linter_config(cfg_dir, project):
    (project / "uv.lock").unlink()
    (project / "pyproject.toml").write_text("[project]\nname = \"x\"\n")
    findings = check(cfg_dir, project)
    messages = [f.message for f in findings]
    assert any("uv.lock" in m for m in messages)
    assert any("ruff" in m for m in messages)
    assert all(f.rule == "tooling-presence" for f in findings)
    (project / "uv.lock").write_text("lock\n")
    (project / "ruff.toml").write_text("")
    assert check(cfg_dir, project) == []


@pytest.mark.parametrize(("linter", "name"), [
    ("ruff", "ruff.toml"), ("ruff", ".ruff.toml"), ("eslint", "eslint.config.js"),
    ("eslint", ".eslintrc.json"), ("biome", "biome.jsonc"), ("mypy", "mypy.ini"),
    ("flake8", ".flake8"), ("golangci", ".golangci.yml"), ("rubocop", ".rubocop.yaml")])
def test_usual_linter_config_names_count(tmp_path, linter, name):
    assert check_tooling(tmp_path, {"linter": linter}) != []
    (tmp_path / name).write_text("")
    assert check_tooling(tmp_path, {"linter": linter}) == []


@pytest.mark.parametrize("pyproject", ["# [tool.ruff] comes later\n", "[tool.ruff-extras]\n",
                                       "not = toml = at all\n"])
def test_only_a_real_pyproject_table_configures_a_linter(tmp_path, pyproject):
    (tmp_path / "pyproject.toml").write_text(pyproject)
    assert check_tooling(tmp_path, {"linter": "ruff"}) != []
    (tmp_path / "pyproject.toml").write_text("[tool.ruff.lint]\nselect = []\n")
    assert check_tooling(tmp_path, {"linter": "ruff"}) == []


def test_patterns_match_case_exactly_on_every_platform(cfg_dir, project):
    (project / "src/pkg/config/legacy.PY").write_text("print('x')\n")
    assert check(cfg_dir, project) == []


def test_no_standards_configured_is_a_config_error(cfg_dir, project):
    (project / ".servan.toml").write_text('profile = "test"\n')
    with pytest.raises(ConfigError, match="standards"):
        check(cfg_dir, project)
    result = CliRunner().invoke(
        app, ["--config-dir", str(cfg_dir), "check", "-p", str(project)])
    assert result.exit_code == 2


def test_cli_findings_exit_3_with_lint_report_shape(cfg_dir, project):
    (project / "src/pkg/config/c.py").write_text("print('debug')\n")
    result = CliRunner().invoke(
        app, ["--config-dir", str(cfg_dir), "check", "-p", str(project)])
    assert result.exit_code == 3
    assert "error: forbidden-literal:" in result.output
    (project / "src/pkg/config/c.py").write_text("x = 1\n")
    result = CliRunner().invoke(
        app, ["--config-dir", str(cfg_dir), "check", "-p", str(project)])
    assert result.exit_code == 0 and "check clean." in result.output


def test_servan_repo_passes_base_plus_python():
    root = pathlib.Path(__file__).resolve().parents[1]
    service = CheckService(ConfigLoader(root / "examples"),
                           StandardsLoader(root / "examples/standards"), SubprocessRunner())
    assert service.check(root) == []
