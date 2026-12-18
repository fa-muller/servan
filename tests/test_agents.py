"""Running OpenCode without its interface."""
import json

import pytest
from fakes import Replies, events

from servan.agents import AgentError, OpenCodeAgent
from servan.config import ConfigError, ModelSpec, ProviderConfig
from servan.errors import ProcessError
from servan.llm import Usage
from servan.team import ResolvedModel

MODEL = ResolvedModel.from_spec("a", ModelSpec(provider="opencode", id="m"),
                                ProviderConfig(kind="builtin"))


def test_text_and_usage_are_collected(tmp_path):
    runner = Replies(events("one", "two"))
    reply = OpenCodeAgent(runner).work("line 1\nline 2", tmp_path, MODEL, "engineer")
    assert reply.text == "one\ntwo"
    assert reply.usage == Usage(620, 14, 1200, 0.5)
    ((argv, stdin),) = runner.calls
    assert argv == ("opencode", "run", "--format", "json", "--model", "opencode/m")
    assert stdin == "line 1\nline 2"


def test_role_is_used_when_the_project_defines_it(tmp_path):
    role = tmp_path / ".opencode/agent/engineer.md"
    role.parent.mkdir(parents=True)
    role.write_text("---\nmode: all\n---\n")
    runner = Replies(events("ok"), events("ok"))
    OpenCodeAgent(runner).work("x", tmp_path, MODEL, "engineer")
    assert runner.calls[0][0][-2:] == ("--agent", "engineer")
    # Only the head decides. A prompt may talk about subagents.
    role.write_text("---\nmode: all\n---\nNever set\nmode: subagent\nin an agent you start.\n")
    OpenCodeAgent(runner).work("x", tmp_path, MODEL, "engineer")
    role.write_text("---\nmode: subagent\n---\n")
    with pytest.raises(ConfigError, match="mode: all"):
        OpenCodeAgent(runner).work("x", tmp_path, MODEL, "engineer")


@pytest.mark.parametrize("answer", [
    events(error="no credit"), ProcessError("exit 1", events(error="no credit"))])
def test_errors_carry_the_reason(tmp_path, answer):
    with pytest.raises(AgentError, match="no credit"):
        OpenCodeAgent(Replies(answer)).work("x", tmp_path, MODEL)


@pytest.mark.parametrize(("error", "reason"), [
    ('"rate limited"', "rate limited"), ('{"name": "APIError", "data": null}', "APIError"),
    ("null", "unknown error"), ("[1]", r"\[1\]")])
def test_error_in_a_shape_servan_does_not_know_is_still_an_error(tmp_path, error, reason):
    output = events("half an answer") + f'\n{{"type": "error", "error": {error}}}'
    with pytest.raises(AgentError, match=reason):
        OpenCodeAgent(Replies(output)).work("x", tmp_path, MODEL)


def test_step_with_empty_fields_keeps_its_tokens(tmp_path):
    step = {"type": "step_finish", "part": {"cost": None, "tokens": {
        "input": 5, "output": 1, "reasoning": None, "cache": None}}}
    reply = OpenCodeAgent(Replies(json.dumps(step))).work("x", tmp_path, MODEL)
    assert reply.usage == Usage(5, 1, 0, 0.0)
