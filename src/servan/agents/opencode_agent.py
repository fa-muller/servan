"""Runs OpenCode without its interface."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ..abstractions import ProcessRunner
from ..errors import ConfigError, MissingToolError, ProcessError
from ..team.resolved_model import ResolvedModel
from .base import AgentError, AgentReply, CodingAgent, Usage

_SUBAGENT = re.compile(r"(?m)^mode:\s*subagent\s*$")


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
                             f"{_error_in(exc.output) or exc}") from exc
        return parse_events(output)


def parse_events(output: str) -> AgentReply:
    texts: list[str] = []
    usage = Usage()
    for event in _events(output):
        part = event.get("part") or {}
        if event.get("type") == "text":
            texts.append(part.get("text", ""))
        elif event.get("type") == "step_finish":
            usage += _usage(part)
    error = _error_in(output)
    if error:
        raise AgentError(f"opencode reported an error: {error}")
    return AgentReply("\n".join(texts).strip(), usage)


def _usage(part: dict[str, Any]) -> Usage:
    tokens = part.get("tokens") or {}
    cache = tokens.get("cache") or {}
    return Usage(tokens_in=tokens.get("input", 0) + cache.get("write", 0),
                 tokens_out=tokens.get("output", 0) + tokens.get("reasoning", 0),
                 tokens_cached=cache.get("read", 0), cost=part.get("cost") or 0.0)


def _events(output: str) -> list[dict[str, Any]]:
    events = []
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue  # plugins print to stdout as well
        if isinstance(event, dict):
            events.append(event)
    return events


def _error_in(output: str) -> str | None:
    for event in _events(output):
        if event.get("type") == "error":
            error = event.get("error") or {}
            return str((error.get("data") or {}).get("message") or error.get("name") or error)
    return None


def _has_role(cwd: Path, role: str) -> bool:
    path = cwd / ".opencode/agent" / f"{role}.md"
    if not path.exists():
        return False
    if _SUBAGENT.search(path.read_text(encoding="utf-8")):
        # OpenCode would fall back to its default agent and only mention it on stderr.
        raise ConfigError(f"{path.name} has `mode: subagent`, which cannot run on its own; "
                          "change it to `mode: all`")
    return True
