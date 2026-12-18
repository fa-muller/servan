"""Runs OpenCode without its interface."""
from __future__ import annotations

from pathlib import Path

from .. import frontmatter
from ..abstractions import ProcessRunner
from ..errors import ConfigError, MissingToolError, ProcessError
from ..library.layout import agent_files
from ..team.resolved_model import ResolvedModel
from .base import AgentError, AgentReply, CodingAgent
from .opencode_events import error_in, parse_events


class OpenCodeAgent(CodingAgent):
    def __init__(self, runner: ProcessRunner) -> None:
        self._runner = runner

    def work(self, prompt: str, cwd: Path, model: ResolvedModel,
             role: str | None = None, timeout: float | None = None) -> AgentReply:
        argv = ["opencode", "run", "--format", "json", "--model", model.qualified_id]
        if role and _has_role(cwd, role):
            argv += ["--agent", role]
        try:
            # On stdin, because the .cmd shim on Windows cuts arguments at the first newline.
            output = self._runner.run(*argv, cwd=cwd, stdin=prompt, timeout=timeout)
        except MissingToolError:
            raise
        except ProcessError as exc:
            raise AgentError(f"opencode with {model.qualified_id} failed: "
                             f"{error_in(exc.output) or exc}") from exc
        return parse_events(output)


def _has_role(cwd: Path, role: str) -> bool:
    paths = agent_files(cwd, role)
    for path in paths:
        if _mode(path) == "subagent":
            # OpenCode would fall back to its default agent and only mention it on stderr.
            raise ConfigError(f"{path.name} has `mode: subagent`, which cannot run on its own; "
                              "change it to `mode: all`")
    return bool(paths)


def _mode(path: Path) -> object:
    """From the head only. A prompt may well contain the words `mode: subagent`."""
    try:
        return frontmatter.split(path.read_text(encoding="utf-8")).fields().get("mode")
    except frontmatter.FrontmatterError:
        return None  # OpenCode reads the file next and reports what is wrong with it
