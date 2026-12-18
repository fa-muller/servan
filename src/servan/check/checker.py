"""Enforces the parts of the standards a machine can check."""
from __future__ import annotations

import fnmatch
import pathlib
import tomllib

from pydantic import BaseModel, ValidationError

from ..abstractions import ProcessRunner
from ..config.loader import ConfigLoader
from ..config.standards_loader import StandardsLoader
from ..config.standards_set import STANDARDS_FILE, SectionValue
from ..errors import ConfigError
from ..files import project_files, read_source
from ..lint import Finding, Severity

LINTER_CONFIGS = ("{}.toml", ".{}.toml", "{}.config.*", ".{}rc*", "{}.json*", "{}.ini", ".{}",
                  ".{}.yml", ".{}.yaml")


class CheckService:
    def __init__(self, config: ConfigLoader, standards: StandardsLoader,
                 runner: ProcessRunner) -> None:
        self._config = config
        self._standards = standards
        self._runner = runner

    def check(self, root: pathlib.Path) -> list[Finding]:
        names = self._config.load_project(root).standards
        if not names:
            raise ConfigError("no standards configured; set standards = [...] in .servan.toml")
        sections = self._standards.load_all(names).sections
        return (self._forbidden_literals(root, sections.get("forbidden", {}))
                + check_tooling(root, sections.get("tooling", {})))

    def _forbidden_literals(self, root: pathlib.Path,
                            forbidden: dict[str, SectionValue]) -> list[Finding]:
        literals = _as_list(forbidden.get("literals"))
        if not literals:
            return []
        include = _as_list(forbidden.get("include")) or ["*"]
        exclude = _as_list(forbidden.get("exclude_paths"))
        findings = []
        for rel in project_files(root, self._runner):
            # STANDARDS.md lists the literals, so it would always fail its own rule.
            if rel == STANDARDS_FILE or not _matches(rel, include) or _matches(rel, exclude):
                continue
            for number, line in enumerate((read_source(root / rel) or "").splitlines(), 1):
                findings += [Finding("forbidden-literal", root / rel,
                                     f"line {number}: forbidden literal '{literal}'",
                                     Severity.ERROR)
                             for literal in literals if literal in line]
        return findings


def check_tooling(root: pathlib.Path, tooling: dict[str, SectionValue]) -> list[Finding]:
    findings = []
    lockfile = tooling.get("lockfile")
    if lockfile and not (root / str(lockfile)).is_file():
        findings.append(Finding("tooling-presence", root / str(lockfile),
                                f"missing lockfile '{lockfile}' required by the standards",
                                Severity.ERROR))
    linter = tooling.get("linter")
    if linter and not _linter_configured(root, str(linter)):
        findings.append(Finding("tooling-presence", root,
                                f"linter '{linter}' has no config file and no "
                                f"[tool.{linter}] in pyproject.toml",
                                Severity.ERROR))
    return findings


def _as_list(value: SectionValue | None) -> list[str]:
    if isinstance(value, list):
        return value
    return [value] if isinstance(value, str) else []


def _matches(rel: str, patterns: list[str]) -> bool:
    # Not fnmatch.fnmatch, which ignores case on Windows only.
    return any(fnmatch.fnmatchcase(rel, pattern) for pattern in patterns)


def _linter_configured(root: pathlib.Path, linter: str) -> bool:
    if any(next(root.glob(pattern.format(linter)), None) for pattern in LINTER_CONFIGS):
        return True
    try:
        pyproject = _Pyproject.model_validate(
            tomllib.loads(read_source(root / "pyproject.toml") or ""))
    except (tomllib.TOMLDecodeError, ValidationError):
        return False
    return linter in pyproject.tool


class _Pyproject(BaseModel):
    """The one table of pyproject.toml that says which tools are configured."""
    tool: dict[str, object] = {}
