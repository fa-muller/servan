"""Turns token usage into money."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ..config.price import ModelPrice
from .session import AgentSession


@dataclass(frozen=True, slots=True)
class CostLine:
    """Usage of one role on one model in one project. `cost` is None without a price."""
    project: str
    role: str
    model_alias: str
    sessions: int
    tokens_in: int
    tokens_out: int
    tokens_cached: int
    cost: float | None


def summarize(sessions: Iterable[AgentSession],
              prices: Mapping[str, ModelPrice]) -> list[CostLine]:
    groups: dict[tuple[str, str, str], list[AgentSession]] = {}
    for session in sessions:
        key = (session.directory or "unknown", session.role or "unknown",
               session.model_alias or "unknown")
        groups.setdefault(key, []).append(session)
    lines = []
    for (project, role, alias), group in sorted(groups.items()):
        tokens_in = sum(s.tokens_in for s in group)
        tokens_out = sum(s.tokens_out for s in group)
        cached = sum(s.tokens_cached for s in group)
        price = prices.get(alias)
        cost = price.cost(tokens_in, tokens_out, cached) if price else None
        lines.append(CostLine(project, role, alias, len(group), tokens_in, tokens_out, cached,
                              cost))
    return lines
