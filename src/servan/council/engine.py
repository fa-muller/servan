"""The council: independent votes, one editor, a bounded number of rounds."""
from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor

from ..config.council_settings import CouncilSettings
from ..config.provider import Zone
from ..errors import ConfigError
from ..logging_setup import get_logger
from ..team.resolver import Team
from .base import VoterBackend
from .minutes import MeetingMinutes, RoundRecord
from .vote import Objection, Vote

_log = get_logger("council.engine")

# A voter may block only within its own lane. Other objections are recorded but don't count.
LANES = {
    "engineer": "feasibility",
    "tester": "testability",
    "reviewer": "correctness-security",
    "librarian": "consistency-with-wiki",
}
EDITOR = "architect"


class CouncilEngine:
    def __init__(self, backend: VoterBackend, settings: CouncilSettings, team: Team) -> None:
        missing = [role for role in (*settings.voters, EDITOR) if role not in team]
        if missing:
            raise ConfigError(f"council roles without a model: {', '.join(missing)}; "
                              "add them to the profile or change [council].voters")
        if not settings.voters:
            raise ConfigError("[council].voters is empty")
        self._backend = backend
        self._settings = settings
        self._team = team

    def run(self, topic: str, proposal: str) -> MeetingMinutes:
        rounds: list[RoundRecord] = []
        digest = None  # voters see nobody else's objections in the first round
        while True:
            votes = self._collect_votes(proposal, digest)
            rounds.append(RoundRecord(number=len(rounds) + 1, proposal_hash=_sha(proposal),
                                      votes=votes))
            blocking = _blocking_objections(votes)
            _log.info("council '%s' round %d: %d blocking", topic, len(rounds), len(blocking))
            if not blocking:
                return MeetingMinutes(topic=topic, rounds=tuple(rounds), outcome="consensus")
            if len(rounds) == self._settings.max_cycles:
                return MeetingMinutes(topic=topic, rounds=tuple(rounds), outcome="escalated",
                                      unresolved=tuple(o.claim for o in blocking))
            digest = "\n".join(f"[{o.id}] {o.claim} (evidence: {o.evidence})" for o in blocking)
            proposal = self._backend.revise(self._team[EDITOR], proposal, digest)

    def _collect_votes(self, proposal: str, digest: str | None) -> tuple[Vote, ...]:
        """Everybody at once, except at a local server, which can hold few models in memory."""
        queues: dict[str, list[str]] = {}
        for name in self._settings.voters:
            model = self._team[name]
            local = model.provider.zone is Zone.LOCAL
            queues.setdefault(model.provider_name if local else f"voter {name}", []).append(name)

        def ask(names: list[str]) -> dict[str, Vote]:
            return {name: self._backend.vote(self._team[name], name, _lane(name),
                                             proposal, digest) for name in names}

        votes: dict[str, Vote] = {}
        with ThreadPoolExecutor(max_workers=len(queues)) as pool:
            for answered in pool.map(ask, queues.values()):
                votes |= answered
        return tuple(votes[name] for name in self._settings.voters)


def _lane(agent: str) -> str:
    return LANES.get(agent, "general")


def _blocking_objections(votes: tuple[Vote, ...]) -> list[Objection]:
    return [objection for vote in votes if vote.blocking and vote.lane == _lane(vote.agent)
            for objection in vote.objections if objection.severity == "must"]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]
