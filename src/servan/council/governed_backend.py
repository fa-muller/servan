"""Applies the data rules to whatever the council sends."""
from __future__ import annotations

from ..governance import AuditLog, Redactor
from ..governance.redactor import MASK
from ..team.resolved_model import ResolvedModel
from .base import VoterBackend
from .engine import EDITOR
from .vote import Vote


class GovernedVoterBackend(VoterBackend):
    """Masks and logs each request before the wrapped backend sends it.

    Cleared roles get the masked text as well: the others read their objections, and the minutes
    go into the wiki.
    """

    def __init__(self, backend: VoterBackend, redactor: Redactor, audit: AuditLog, *,
                 meeting: str, spec: str, boss: str) -> None:
        self._backend = backend
        self._redactor = redactor
        self._audit = audit
        self._meeting = meeting
        self._spec = spec
        self._boss = boss

    def vote(self, voter: ResolvedModel, agent: str, lane: str,
             proposal: str, objection_digest: str | None) -> Vote:
        proposal, digest = self._outgoing(agent, voter, (self._spec,), proposal,
                                          objection_digest or "")
        return self._backend.vote(voter, agent, lane, proposal,
                                  None if objection_digest is None else digest)

    def revise(self, editor: ResolvedModel, proposal: str, blocking_digest: str) -> str:
        proposal, digest = self._outgoing(EDITOR, editor, (self._spec,), proposal,
                                          blocking_digest)
        return self._backend.revise(editor, proposal, digest)

    def boss_question(self, boss: ResolvedModel, topic: str,
                      unresolved: tuple[str, ...]) -> str:
        topic, *claims = self._outgoing(self._boss, boss, (), topic, *unresolved)
        return self._backend.boss_question(boss, topic, tuple(claims))

    def _outgoing(self, role: str, model: ResolvedModel, files: tuple[str, ...],
                  *texts: str) -> list[str]:
        clean = [self._redactor.redact(text) for text in texts]
        masked = sum(after.count(MASK) - before.count(MASK)
                     for before, after in zip(texts, clean, strict=True))
        self._audit.sent(self._meeting, role, model.model_id, model.provider_name,
                         model.provider.zone, files, masked)
        return clean
