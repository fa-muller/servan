"""Voter backends over a fake HTTP layer, and the minutes they end up in."""
import json

import pytest
from fakes import FixedClock, Replies, events

from servan.agents import OpenCodeAgent
from servan.config import ModelSpec, ProjectConfig, ProviderConfig
from servan.council import (
    AgentVoterBackend,
    CouncilError,
    MeetingMinutes,
    MinutesWriter,
    OllamaVoterBackend,
    OpenAICompatibleVoterBackend,
    RoundRecord,
    Vote,
    http,
)
from servan.errors import ConfigError
from servan.governance import AccessPolicy
from servan.team import ResolvedModel

OLLAMA = ProviderConfig(kind="openai-compatible", base_url="http://localhost:11434/v1")
API = ProviderConfig(kind="openai-compatible", base_url="https://api.example.com/v1",
                     api_key_env="SERVAN_TEST_KEY")

VOTE_PAYLOAD = Vote(agent="SPOOFED", lane="spoofed", verdict="approve", blocking=False,
                    steelman_against="could be wrong", confidence=0.9).model_dump()


def _model(provider: ProviderConfig) -> ResolvedModel:
    return ResolvedModel.from_spec("alias/x", ModelSpec(provider="p", id="model-1"), provider)


AGENT_MODEL = _model(ProviderConfig(kind="builtin"))


def test_ollama_vote_uses_schema_and_forces_attribution(monkeypatch):
    sent = {}

    def fake_post(url, payload, headers=None, timeout=120):
        sent.update(url=url, payload=payload)
        return {"message": {"content": json.dumps(VOTE_PAYLOAD)}}

    monkeypatch.setattr(http, "post_json", fake_post)
    vote = OllamaVoterBackend().vote(_model(OLLAMA), "engineer", "feasibility", "spec", None)
    assert vote.agent == "engineer" and vote.lane == "feasibility"
    assert sent["url"] == "http://localhost:11434/api/chat"
    assert sent["payload"]["model"] == "model-1"
    assert sent["payload"]["format"]["title"] == "Vote"
    assert sent["payload"]["stream"] is False


def test_ollama_revise_and_boss_question(monkeypatch):
    monkeypatch.setattr(http, "post_json",
                        lambda url, payload, headers=None, timeout=120:
                        {"message": {"content": " revised text "}})
    backend = OllamaVoterBackend()
    assert backend.revise(_model(OLLAMA), "spec", "[R1] claim") == "revised text"
    assert backend.boss_question(_model(OLLAMA), "topic", ("claim",)) == "revised text"


def test_ollama_off_schema_response_fails_loud(monkeypatch):
    monkeypatch.setattr(http, "post_json",
                        lambda url, payload, headers=None, timeout=120:
                        {"message": {"content": "not json"}})
    with pytest.raises(CouncilError, match="does not fit the schema"):
        OllamaVoterBackend().vote(_model(OLLAMA), "engineer", "feasibility", "spec", None)


def test_openai_vote_reads_key_from_env(monkeypatch):
    sent = {}
    monkeypatch.setenv("SERVAN_TEST_KEY", "sekret")

    def fake_post(url, payload, headers=None, timeout=120):
        sent.update(url=url, payload=payload, headers=headers)
        return {"choices": [{"message": {"content": json.dumps(VOTE_PAYLOAD)}}]}

    monkeypatch.setattr(http, "post_json", fake_post)
    vote = OpenAICompatibleVoterBackend(API).vote(_model(API), "reviewer",
                                                  "correctness-security", "spec", "digest")
    assert vote.agent == "reviewer"
    assert sent["url"] == "https://api.example.com/v1/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer sekret"
    assert sent["payload"]["response_format"]["json_schema"]["schema"]["title"] == "Vote"


def test_openai_vote_from_a_server_that_ignores_the_response_format(monkeypatch):
    sent = {}
    monkeypatch.setenv("SERVAN_TEST_KEY", "sekret")

    def fake_post(url, payload, headers=None, timeout=120):
        sent.update(payload)
        text = f"Here is my vote:\n```json\n{json.dumps(VOTE_PAYLOAD)}\n```"
        return {"choices": [{"message": {"content": text}}]}

    monkeypatch.setattr(http, "post_json", fake_post)
    vote = OpenAICompatibleVoterBackend(API).vote(_model(API), "reviewer", "lane", "spec", None)
    assert vote.agent == "reviewer"
    assert "steelman_against" in sent["messages"][0]["content"]


def test_openai_missing_key_env_fails_loud(monkeypatch):
    monkeypatch.delenv("SERVAN_TEST_KEY", raising=False)
    with pytest.raises(ConfigError, match="SERVAN_TEST_KEY"):
        OpenAICompatibleVoterBackend(API).vote(_model(API), "reviewer", "lane", "spec", None)


def test_agent_votes_get_a_second_chance():
    vote = json.dumps({"agent": "someone", "lane": "x", "verdict": "approve", "blocking": False,
                       "steelman_against": "none", "confidence": 0.5})
    runner = Replies(events("I approve."), events(f"```json\n{vote}\n```"))
    policy = AccessPolicy(ProjectConfig(), {})
    parsed = AgentVoterBackend(OpenCodeAgent(runner), policy).vote(
        AGENT_MODEL, "tester", "testability", "spec", None)
    assert parsed.agent == "tester" and parsed.verdict == "approve"
    with pytest.raises(CouncilError):
        AgentVoterBackend(OpenCodeAgent(Replies(events("no"), events("no"))), policy).vote(
            AGENT_MODEL, "tester", "testability", "spec", None)


def test_minutes_writer(tmp_path):
    vote = Vote(agent="reviewer", lane="correctness-security", verdict="object", blocking=True,
                objections=({"id": "R1", "claim": "race condition", "severity": "must",
                             "evidence": "spec §3"},),
                steelman_against="it might be fine", confidence=0.7)
    minutes = MeetingMinutes(topic="Rate Limiter", outcome="escalated",
                             rounds=(RoundRecord(number=1, proposal_hash="abc123def456",
                                                 votes=(vote,)),),
                             unresolved=("race condition",))
    path = MinutesWriter(FixedClock()).write(tmp_path, minutes)
    assert path == tmp_path / "wiki" / "meetings" / "2026-08-07-rate-limiter.md"
    text = path.read_text(encoding="utf-8")
    assert "type: meeting" in text
    assert "proposal `abc123def456`" in text
    assert "| reviewer | correctness-security | object | yes | 0.70 |" in text
    assert "race condition" in text and "spec §3" in text


def test_minutes_of_a_second_meeting_do_not_replace_the_first(tmp_path):
    """After an escalation you change the spec and ask again, often on the same day."""
    vote = Vote(agent="tester", lane="testability", verdict="object", blocking=True,
                objections=({"id": "T1", "claim": "no way to test it:\n\n# Why\n- it is random",
                             "severity": "must", "evidence": "line 2\nand 3"},),
                counter_proposal="seed it\nper test", steelman_against="-", confidence=0.5)
    minutes = MeetingMinutes(topic="Shuffle", outcome="escalated", unresolved=("a\nb",),
                             rounds=(RoundRecord(number=1, proposal_hash="0", votes=(vote,)),))
    writer = MinutesWriter(FixedClock())
    paths = [writer.write(tmp_path, minutes) for _ in range(3)]
    assert [path.name for path in paths] == [
        "2026-08-07-shuffle.md", "2026-08-07-shuffle-2.md", "2026-08-07-shuffle-3.md"]
    lines = paths[0].read_text(encoding="utf-8").splitlines()
    assert ("- [T1] (tester, must) no way to test it: # Why - it is random "
            "(evidence: line 2 and 3)") in lines
    assert "- tester: seed it per test" in lines and "- a b" in lines
    assert not [line for line in lines if line.startswith("# Why")]


def test_empty_reply_is_not_a_question(monkeypatch):
    monkeypatch.setattr(http, "post_json",
                        lambda url, payload, headers=None, timeout=120:
                        {"choices": [{"message": {"content": None}}]})
    monkeypatch.setenv("SERVAN_TEST_KEY", "sekret")
    with pytest.raises(CouncilError, match="expected text"):
        OpenAICompatibleVoterBackend(API).boss_question(_model(API), "topic", ("claim",))
