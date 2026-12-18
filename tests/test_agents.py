"""Running OpenCode without its interface."""
import json

import pytest

from servan.agents import AgentError, OpenCodeAgent
from servan.config import ConfigError, ModelSpec, ProjectConfig, ProviderConfig
from servan.council import AgentVoterBackend, CouncilError
from servan.errors import ProcessError
from servan.governance import AccessPolicy
from servan.llm import Usage
from servan.team import ResolvedModel

MODEL = ResolvedModel.from_spec("a", ModelSpec(provider="opencode", id="m"),
                                ProviderConfig(kind="builtin"))


def events(*texts, error=None):
    step = {"type": "step_finish", "part": {"cost": 0.25, "tokens": {
        "input": 300, "output": 5, "reasoning": 2, "cache": {"read": 600, "write": 10}}}}
    lines = ["a plugin says hello"]
    for text in texts:
        lines += [json.dumps({"type": "text", "part": {"text": text}}), json.dumps(step)]
    if error:
        lines.append(json.dumps({"type": "error", "error": {"data": {"message": error}}}))
    return "\n".join(lines)


class Replies:
    def __init__(self, *replies):
        self._replies = list(replies)
        self.calls = []

    def run(self, *argv, cwd=None, stdin="", timeout=None):
        self.calls.append((argv, stdin))
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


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
    runner = Replies(events("ok"))
    OpenCodeAgent(runner).work("x", tmp_path, MODEL, "engineer")
    assert runner.calls[0][0][-2:] == ("--agent", "engineer")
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


def test_agent_votes_get_a_second_chance():
    vote = json.dumps({"agent": "someone", "lane": "x", "verdict": "approve", "blocking": False,
                       "steelman_against": "none", "confidence": 0.5})
    runner = Replies(events("I approve."), events(f"```json\n{vote}\n```"))
    policy = AccessPolicy(ProjectConfig(), {})
    parsed = AgentVoterBackend(OpenCodeAgent(runner), policy).vote(MODEL, "tester", "testability",
                                                                   "spec", None)
    assert parsed.agent == "tester" and parsed.verdict == "approve"
    with pytest.raises(CouncilError):
        AgentVoterBackend(OpenCodeAgent(Replies(events("no"), events("no"))), policy).vote(
            MODEL, "tester", "testability", "spec", None)
