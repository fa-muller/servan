"""The council loop with a scripted backend."""
import threading

import pytest

from servan.config import ConfigError, CouncilSettings, ModelSpec, ProviderConfig
from servan.council import CouncilEngine, Objection, Vote, VoterBackend
from servan.team import ResolvedModel


class _FakeBackend(VoterBackend):
    def __init__(self, object_rounds: int) -> None:
        self._object_rounds = object_rounds
        self._round = 0
        self.revisions = 0

    def vote(self, voter, agent, lane, proposal, objection_digest):
        objecting = self._round < self._object_rounds and agent == "reviewer"
        return Vote(
            agent=agent, lane=lane,
            verdict="object" if objecting else "approve",
            blocking=objecting,
            objections=(Objection(id="R1", claim="race condition", severity="must",
                                  evidence="spec §3"),) if objecting else (),
            steelman_against="n/a", confidence=0.8,
        )

    def revise(self, editor, proposal, blocking_digest):
        self._round += 1
        self.revisions += 1
        return proposal + f"\n<!-- revision {self.revisions} -->"

    def boss_question(self, boss, topic, unresolved):
        return "boss question"


ROLES = ("engineer", "tester", "reviewer", "librarian", "architect")


def _team(roles=ROLES, provider_of=lambda role: "p"):
    provider = ProviderConfig(kind="openai-compatible", base_url="http://x")
    return {role: ResolvedModel.from_spec(
        role, ModelSpec(provider=provider_of(role), id=role), provider) for role in roles}


def test_consensus_first_round():
    minutes = CouncilEngine(_FakeBackend(0), CouncilSettings(), _team()).run("t", "proposal")
    assert minutes.outcome == "consensus" and len(minutes.rounds) == 1


def test_revision_then_consensus():
    backend = _FakeBackend(1)
    minutes = CouncilEngine(backend, CouncilSettings(), _team()).run("t", "proposal")
    assert minutes.outcome == "consensus" and len(minutes.rounds) == 2 and backend.revisions == 1


def test_deadlock_escalates_with_dissent_preserved():
    minutes = CouncilEngine(_FakeBackend(99), CouncilSettings(), _team()).run("t", "proposal")
    assert minutes.outcome == "escalated"
    assert minutes.unresolved == ("race condition",)


@pytest.mark.parametrize("absent", ["tester", "architect"])
def test_council_needs_every_role_it_names(absent):
    team = _team(role for role in ROLES if role != absent)
    with pytest.raises(ConfigError, match=f"without a model: {absent}"):
        CouncilEngine(_FakeBackend(0), CouncilSettings(), team)


def test_council_without_voters_is_rejected():
    with pytest.raises(ConfigError, match="voters is empty"):
        CouncilEngine(_FakeBackend(0), CouncilSettings(voters=()), _team())


class _MeetingBackend(_FakeBackend):
    """Each vote waits until a voter from every provider has started."""

    def __init__(self, providers):
        super().__init__(0)
        self._barrier = threading.Barrier(providers, timeout=5)

    def vote(self, voter, agent, lane, proposal, objection_digest):
        self._barrier.wait()
        return super().vote(voter, agent, lane, proposal, objection_digest)


def test_providers_vote_in_parallel_and_minutes_keep_the_order():
    settings = CouncilSettings(voters=("engineer", "tester", "reviewer"))
    team = _team(provider_of=lambda role: role)
    minutes = CouncilEngine(_MeetingBackend(3), settings, team).run("t", "proposal")
    assert [vote.agent for vote in minutes.rounds[0].votes] == ["engineer", "tester", "reviewer"]
