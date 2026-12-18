"""Comparing two models on golden beads."""
import importlib
import textwrap
from pathlib import Path

import pytest
from fakes import RecordingRunner
from typer.testing import CliRunner

from servan.agents import OpenCodeAgent
from servan.canary import AgentTrial, CanaryRunner
from servan.canary.agent_trial import parse_bead
from servan.canary.trial import BeadTrial
from servan.cli.app import app
from servan.config import GlobalConfig, ModelSpec, ProjectConfig, ProviderConfig
from servan.config.run_config import RunConfig
from servan.errors import ConfigError, MissingToolError, ProcessError
from servan.team import ResolvedModel, TeamResolver


def _config() -> GlobalConfig:
    provider = ProviderConfig(kind="openai-compatible", base_url="http://x")
    return GlobalConfig(
        providers={"ollama": provider},
        models={"local/coder": ModelSpec(provider="ollama", id="qwen3-coder:30b"),
                "local/new": ModelSpec(provider="ollama", id="qwen3-coder:14b")},
        profiles={"test": {"orchestrator": "local/coder", "engineer": "local/coder"}},
    )


def _canary(trial: BeadTrial, runner) -> CanaryRunner:
    config = _config()
    return CanaryRunner(config, TeamResolver(config), trial, runner)


def _config_model() -> ResolvedModel:
    config = _config()
    spec = config.models["local/new"]
    return ResolvedModel.from_spec("local/new", spec, config.providers[spec.provider])


class Failing:
    """A runner whose `broken` command raises the given error."""

    def __init__(self, broken, error):
        self._broken, self._error = broken, error

    def run(self, *argv, cwd=None, **_):
        if argv[0] == self._broken:
            raise self._error
        return ""


class FakeTrial(BeadTrial):
    """Models whose id is in `failing_ids` fail beads b2/b4; everyone else passes."""

    def __init__(self, failing_ids: set[str]) -> None:
        self._failing = failing_ids

    def trial(self, worktree, bead, model, role, timeout) -> bool:
        return not (model.model_id in self._failing and bead.stem in {"b2", "b4"})


def _beads(root: Path, names=("b1", "b2", "b3", "b4")) -> None:
    golden = root / "tasks" / "golden"
    golden.mkdir(parents=True)
    for name in names:
        (golden / f"{name}.md").write_text(f"# {name}\n\ndo the thing\n")


def test_pass_rates_and_worktree_isolation(tmp_path):
    _beads(tmp_path)
    runner = RecordingRunner()
    report = _canary(FakeTrial({"qwen3-coder:14b"}), runner).run(
        tmp_path, ProjectConfig(profile="test"), "engineer", "local/new")
    assert report.incumbent == "local/coder" and report.candidate == "local/new"
    assert report.incumbent_pass_rate == 1.0
    assert report.candidate_pass_rate == 0.5
    assert report.regressed
    scratch = [argv[4] for argv in runner.commands if argv[:3] == ("git", "worktree", "add")]
    assert len(set(scratch)) == 8
    assert not any(Path(folder).exists() for folder in scratch)
    assert runner.commands.count(("git", "worktree", "prune", "--expire", "now")) == 8
    assert all(cwd == tmp_path for _, cwd in runner.calls)


def test_missing_opencode_stops_the_canary(tmp_path):
    _beads(tmp_path)
    runner = Failing("opencode", MissingToolError("`opencode` not found on PATH"))
    with pytest.raises(MissingToolError):
        _canary(AgentTrial(OpenCodeAgent(runner), runner), runner).run(
            tmp_path, ProjectConfig(profile="test"), "engineer", "local/new")


def test_failing_cleanup_does_not_hide_why_the_trial_stopped(tmp_path):
    _beads(tmp_path, ("b1",))

    class Stopped(BeadTrial):
        def trial(self, worktree, bead, model, role, timeout) -> bool:
            raise MissingToolError("`opencode` not found on PATH")

    class NoPrune:
        def run(self, *argv, **_):
            if "prune" in argv:
                raise ProcessError("prune failed")
            return ""

    with pytest.raises(MissingToolError, match="opencode"):
        _canary(Stopped(), NoPrune()).run(
            tmp_path, ProjectConfig(profile="test"), "engineer", "local/new")


def test_incumbent_that_passes_nothing_proves_nothing(tmp_path):
    _beads(tmp_path)
    runner = Failing("sh", ProcessError("2 failed"))
    with pytest.raises(ConfigError, match="passes none of the golden beads"):
        _canary(AgentTrial(OpenCodeAgent(runner), runner), runner).run(
            tmp_path, ProjectConfig(profile="test"), "engineer", "local/new")


def test_agent_and_check_get_the_time_limit_of_the_project(tmp_path):
    _beads(tmp_path, ("b1",))
    limits = []

    class Timed:
        def run(self, *argv, timeout=None, **_):
            limits.append((argv[0], timeout))
            return ""

    project = ProjectConfig(profile="test", run=RunConfig(timeout_minutes=2))
    _canary(AgentTrial(OpenCodeAgent(Timed()), Timed()), RecordingRunner()).run(
        tmp_path, project, "engineer", "local/new")
    assert limits == [("opencode", 120), ("sh", 120)] * 2


def test_bead_that_runs_out_of_time_counts_as_failed(tmp_path):
    runner = Failing("opencode", ProcessError("`opencode run` did not finish within 120s"))
    bead = tmp_path / "b.md"
    bead.write_text("Add a button.\n")
    assert not AgentTrial(OpenCodeAgent(runner), runner).trial(
        tmp_path, bead, _config_model(), "engineer", 120)


def test_golden_bead_frontmatter_names_the_check(tmp_path):
    bead = tmp_path / "b.md"
    bead.write_text("---\ncheck: npm test\n---\nAdd a button.\n")
    assert parse_bead(bead) == ("Add a button.", "npm test")
    bead.write_text("Add a button.\n")
    assert parse_bead(bead) == ("Add a button.", "uv run pytest -q")
    bead.write_text("---\ncheck: npm test\n")
    with pytest.raises(ConfigError, match="never closed"):
        parse_bead(bead)


def test_unknown_candidate_alias_fails_loud(tmp_path):
    _beads(tmp_path)
    with pytest.raises(ConfigError, match="unknown model alias 'nope'"):
        _canary(FakeTrial(set()), RecordingRunner()).run(
            tmp_path, ProjectConfig(profile="test"), "engineer", "nope")


def test_missing_golden_beads_fail_loud(tmp_path):
    with pytest.raises(ConfigError, match="golden beads"):
        _canary(FakeTrial(set()), RecordingRunner()).run(
            tmp_path, ProjectConfig(profile="test"), "engineer", "local/new")


@pytest.fixture
def canary_env(tmp_path, monkeypatch):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "providers.toml").write_text(textwrap.dedent("""\
        schema = 1
        [providers.ollama]
        kind = "openai-compatible"
        base_url = "http://localhost:11434/v1"
        api_key = "ollama"
    """))
    (cfg / "models.toml").write_text(textwrap.dedent("""\
        schema = 1
        [models]
        "local/coder" = { provider = "ollama", id = "qwen3-coder:30b" }
        "local/new"   = { provider = "ollama", id = "qwen3-coder:14b" }
    """))
    (cfg / "profiles.toml").write_text(textwrap.dedent("""\
        schema = 1
        [profiles.test]
        orchestrator = "local/coder"
        engineer     = "local/coder"
    """))
    monkeypatch.setenv("SERVAN_CONFIG_DIR", str(cfg))
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".servan.toml").write_text('profile = "test"\n')
    _beads(project)
    return project


def _patch_trial(monkeypatch, trial: BeadTrial) -> None:
    cli = importlib.import_module("servan.cli.app")
    monkeypatch.setattr(cli, "AgentTrial", lambda agent, runner: trial)
    monkeypatch.setattr(cli, "SubprocessRunner", RecordingRunner)


def test_regression_exit5_with_table(canary_env, monkeypatch):
    _patch_trial(monkeypatch, FakeTrial({"qwen3-coder:14b"}))
    result = CliRunner().invoke(app, ["canary", "engineer", "local/new", "-p", str(canary_env)])
    assert result.exit_code == 5
    assert "| incumbent | local/coder | 100% |" in result.output
    assert "| candidate | local/new | 50% |" in result.output
    assert "regression" in result.output


def test_no_regression_exit0(canary_env, monkeypatch):
    _patch_trial(monkeypatch, FakeTrial(set()))
    result = CliRunner().invoke(app, ["canary", "engineer", "local/new", "-p", str(canary_env)])
    assert result.exit_code == 0, result.output
    assert "| candidate | local/new | 100% |" in result.output
