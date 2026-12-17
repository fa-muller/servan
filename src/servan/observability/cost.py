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


def usage_cost(tokens_in: int, tokens_out: int, tokens_cached: int,
               price: ModelPrice | None) -> float | None:
    """USD, or None without a price. Without a cache rate, cached tokens cost the input rate."""
    if price is None:
        return None
    cached_rate = price.input_per_m if price.cached_per_m is None else price.cached_per_m
    return (tokens_in * price.input_per_m + tokens_cached * cached_rate
            + tokens_out * price.output_per_m) / 1_000_000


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
        lines.append(CostLine(project, role, alias, len(group), tokens_in, tokens_out, cached,
                              usage_cost(tokens_in, tokens_out, cached, prices.get(alias))))
    return lines
