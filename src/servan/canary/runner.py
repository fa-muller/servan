"""Compares two models on the project's golden beads before a swap."""
from __future__ import annotations

import pathlib
import tempfile
from dataclasses import dataclass

from ..abstractions import ProcessRunner
from ..config.global_config import GlobalConfig
from ..config.project_config import ProjectConfig
from ..errors import ConfigError, ProcessError
from ..logging_setup import get_logger
from ..team.resolved_model import ResolvedModel
from ..team.resolver import TeamResolver
from .trial import BeadTrial

_log = get_logger("canary.runner")


@dataclass(frozen=True, slots=True)
class CanaryReport:
    role: str
    incumbent: str
    candidate: str
    incumbent_pass_rate: float
    candidate_pass_rate: float

    @property
    def regressed(self) -> bool:
        return self.candidate_pass_rate < self.incumbent_pass_rate


class CanaryRunner:
    def __init__(self, config: GlobalConfig, resolver: TeamResolver, trial: BeadTrial,
                 runner: ProcessRunner) -> None:
        self._config = config
        self._resolver = resolver
        self._trial = trial
        self._runner = runner

    def run(self, root: pathlib.Path, project: ProjectConfig,
            role: str, candidate_alias: str) -> CanaryReport:
        team = self._resolver.resolve(project)
        incumbent = team.get(role)
        if incumbent is None:
            raise ConfigError(f"role '{role}' not in the profile, defined: {sorted(team)}")
        candidate = self._resolve_alias(candidate_alias)
        beads = _golden_beads(root)
        # The same limit as for an attempt in `servan run`, so that a model that hangs fails.
        timeout = project.run.timeout_minutes * 60
        incumbent_rate = self._pass_rate(root, beads, incumbent, role, timeout)
        if incumbent_rate == 0:
            raise ConfigError(f"incumbent {incumbent.alias} passes none of the golden beads, so "
                              "no candidate could regress; check tasks/golden and the logfile")
        return CanaryReport(role, incumbent.alias, candidate.alias, incumbent_rate,
                            self._pass_rate(root, beads, candidate, role, timeout))

    def _resolve_alias(self, alias: str) -> ResolvedModel:
        spec = self._config.models.get(alias)
        if spec is None:
            raise ConfigError(f"unknown model alias '{alias}', not in models.toml")
        return ResolvedModel.from_spec(alias, spec, self._config.providers[spec.provider])

    def _pass_rate(self, root: pathlib.Path, beads: list[pathlib.Path],
                   model: ResolvedModel, role: str, timeout: float) -> float:
        passed = sum(self._passes(root, bead, model, role, timeout) for bead in beads)
        _log.info("canary %s: %d/%d passed", model.alias, passed, len(beads))
        return passed / len(beads)

    def _passes(self, root: pathlib.Path, bead: pathlib.Path, model: ResolvedModel,
                role: str, timeout: float) -> bool:
        """Every attempt gets its own worktree, so no bead sees another's changes."""
        try:
            with tempfile.TemporaryDirectory(prefix="servan-canary-",
                                             ignore_cleanup_errors=True) as scratch:
                self._runner.run("git", "worktree", "add", "--detach", scratch, "HEAD", cwd=root)
                passed = self._trial.trial(pathlib.Path(scratch), bead, model, role, timeout)
        except BaseException:
            # What stopped the trial is what the user has to hear, not what prune says after it.
            try:
                self._prune(root)
            except ProcessError as exc:
                _log.warning("worktrees were not pruned: %s", exc)
            raise
        self._prune(root)
        return passed

    def _prune(self, root: pathlib.Path) -> None:
        self._runner.run("git", "worktree", "prune", "--expire", "now", cwd=root)


def _golden_beads(root: pathlib.Path) -> list[pathlib.Path]:
    golden = root / "tasks" / "golden"
    beads = sorted(golden.glob("*.md"))
    if not beads:
        raise ConfigError(f"no golden beads in {golden}; add at least one markdown task")
    return beads
