"""Adds servan to an existing repository without touching the files already there."""
from __future__ import annotations

import pathlib
from dataclasses import dataclass
from enum import StrEnum

from ..abstractions import ProcessRunner
from ..errors import ProcessError
from ..files import read_utf8, write_text
from ..logging_setup import get_logger
from ..survey import DEFAULT_OUT, SurveyCollector
from .base import (
    HOOKS_DIR,
    ScaffoldError,
    TemplateSource,
    init_ledger,
    is_executable,
    mark_executable,
    write_template_file,
)

_log = get_logger("scaffold.init")

GITIGNORE_MARKER = "# --- servan ---"
ADOPTED_AGENTS = "AGENTS.servan.md"


class ActionKind(StrEnum):
    """The word a line of the plan starts with."""
    CREATE = "create"
    KEEP = "keep"
    APPEND = "append"
    GIT = "git"
    RUN = "run"


class Step(StrEnum):
    """What `apply` does for an action. The printed word does not say: `run` covers two steps."""
    NOTHING = "nothing"
    WRITE_FILE = "write-file"
    APPEND_IGNORES = "append-ignores"
    INIT_LEDGER = "init-ledger"
    SET_HOOKS_PATH = "set-hooks-path"
    SURVEY = "survey"


@dataclass(frozen=True, slots=True)
class InitAction:
    """One line of the plan. `path` is what the line names: a file, a git setting or a command.

    `content` is the template file a step writes or takes its lines from.
    """
    kind: ActionKind
    path: str
    detail: str = ""
    step: Step = Step.NOTHING
    content: bytes = b""

    @property
    def line(self) -> str:
        return f"{self.kind} {self.path}" + (f" ({self.detail})" if self.detail else "")


class InitService:
    def __init__(self, templates: TemplateSource, runner: ProcessRunner,
                 survey: SurveyCollector) -> None:
        self._templates = templates
        self._runner = runner
        self._survey = survey

    def plan(self, root: pathlib.Path, *, scan: bool = False,
             with_ledger: bool = True) -> list[InitAction]:
        return self._plan(root.expanduser().resolve(), scan, with_ledger)

    def apply(self, root: pathlib.Path, *, scan: bool = False,
              with_ledger: bool = True) -> list[InitAction]:
        """Carry out the plan and return it."""
        root = root.expanduser().resolve()
        actions = self._plan(root, scan, with_ledger)
        steps = {action.step for action in actions}
        # Before anything is written, or the inventory would describe the scaffold.
        report = self._survey.collect(root) if Step.SURVEY in steps else None
        for action in actions:
            match action.step:
                case Step.WRITE_FILE:
                    write_template_file(root / action.path, action.path, action.content)
                case Step.APPEND_IGNORES:
                    _append_gitignore(root / action.path, action.content)
                case Step.INIT_LEDGER:
                    self._init_ledger(root)
                case Step.SET_HOOKS_PATH:
                    self._set_hooks_path(root, HOOKS_DIR)
        mark_executable(self._runner, root, [action.path for action in actions
                                             if action.step is Step.WRITE_FILE
                                             and is_executable(action.path)])
        if report is not None:
            self._survey.write(report, root / DEFAULT_OUT)
        _log.info("init %s: %d actions", root, len(actions))
        return actions

    def _plan(self, root: pathlib.Path, scan: bool, with_ledger: bool) -> list[InitAction]:
        if not (root / ".git").exists():
            raise ScaffoldError(f"{root} is not a git repo; run `git init` first")
        actions = [self._file_action(root, rel, content)
                   for rel, content in sorted(self._templates.read_files().items())]
        if with_ledger and not (root / ".beads").exists():
            actions.append(InitAction(ActionKind.RUN, "bd init", step=Step.INIT_LEDGER))
        hooks = self._hooks_path(root)
        if hooks is None:
            stopped = _hooks_in_use(root)
            warning = f"; {', '.join(stopped)} in .git/hooks will no longer run" if stopped else ""
            actions.append(InitAction(ActionKind.GIT, "core.hooksPath",
                                      f"set to {HOOKS_DIR}{warning}", Step.SET_HOOKS_PATH))
        else:
            actions.append(InitAction(ActionKind.KEEP, "core.hooksPath", f"already {hooks}"))
        if scan:
            actions.append(InitAction(ActionKind.RUN, "servan survey",
                                      f"{DEFAULT_OUT.as_posix()}/inventory.{{md,json}}",
                                      Step.SURVEY))
        return actions

    @staticmethod
    def _file_action(root: pathlib.Path, rel: str, content: bytes) -> InitAction:
        if not (root / rel).exists():
            return InitAction(ActionKind.CREATE, rel,
                              "staged as executable" if is_executable(rel) else "",
                              Step.WRITE_FILE, content)
        if rel == "AGENTS.md":
            if (root / ADOPTED_AGENTS).exists():
                return InitAction(ActionKind.KEEP, ADOPTED_AGENTS, "already adopted")
            return InitAction(ActionKind.CREATE, ADOPTED_AGENTS,
                              "from template AGENTS.md; AGENTS.md untouched",
                              Step.WRITE_FILE, content)
        if rel == ".gitignore":
            missing = _missing_ignores(content, root / rel)
            if missing:
                return InitAction(ActionKind.APPEND, rel,
                                  f"{len(missing)} line(s) under {GITIGNORE_MARKER}",
                                  Step.APPEND_IGNORES, content)
            return InitAction(ActionKind.KEEP, rel, "all template lines present")
        return InitAction(ActionKind.KEEP, rel, "exists")

    def _init_ledger(self, root: pathlib.Path) -> None:
        own_hooks = self._hooks_path(root)
        init_ledger(self._runner, root)
        if own_hooks:  # bd has just replaced them with its own
            self._set_hooks_path(root, own_hooks)

    def _hooks_path(self, root: pathlib.Path) -> str | None:
        try:
            return self._runner.run("git", "config", "core.hooksPath", cwd=root).strip() or None
        except ProcessError:
            return None  # git exits non-zero when the key is unset

    def _set_hooks_path(self, root: pathlib.Path, value: str) -> None:
        self._runner.run("git", "config", "core.hooksPath", value, cwd=root)


def _hooks_in_use(root: pathlib.Path) -> list[str]:
    """Hooks in git's own folder, which it stops reading once core.hooksPath is set."""
    folder = root / ".git" / "hooks"
    if not folder.is_dir():
        return []
    return sorted(path.name for path in folder.iterdir()
                  if path.is_file() and path.suffix != ".sample")


def _missing_ignores(template: bytes, target: pathlib.Path) -> list[str]:
    existing = read_utf8(target).splitlines()
    return [line for line in template.decode().splitlines()
            if line.strip() and not line.startswith("#") and line not in existing]


def _append_gitignore(path: pathlib.Path, template: bytes) -> None:
    missing = _missing_ignores(template, path)
    text = read_utf8(path)
    eol = "\r\n" if "\r\n" in text else "\n"
    if GITIGNORE_MARKER in text:
        text = text.replace(GITIGNORE_MARKER, eol.join([GITIGNORE_MARKER, *missing]), 1)
    else:
        if text and not text.endswith("\n"):
            text += eol
        text += eol.join(["", GITIGNORE_MARKER, *missing, ""])
    write_text(path, text)
