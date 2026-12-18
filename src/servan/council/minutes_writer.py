"""Writes council minutes into the wiki, dissent included."""
from __future__ import annotations

import itertools
import json
import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from ..abstractions import Clock
from ..files import write_text
from .minutes import MeetingMinutes


class MinutesWriter:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def write(self, root: Path, minutes: MeetingMinutes) -> Path:
        """A meeting about the same topic on the same day gets a number, so none is lost."""
        date = self._clock.now()
        name = f"{date:%Y-%m-%d}-{_slug(minutes.topic)}"
        folder = root / "wiki" / "meetings"
        path = next(path for path in (folder / f"{name}{suffix}.md" for suffix in _suffixes())
                    if not path.exists())
        write_text(path, _render(minutes, date))
        return path


def _render(minutes: MeetingMinutes, date: datetime) -> str:
    lines = [
        "---",
        "type: meeting",
        f"title: {json.dumps(f'Council: {minutes.topic}', ensure_ascii=False)}",
        f"timestamp: {date:%Y-%m-%d}",
        "status: current",
        "---",
        "",
        f"# Council: {minutes.topic}",
        "",
        f"_outcome: {minutes.outcome}, rounds: {len(minutes.rounds)}_",
        "",
    ]
    for round_ in minutes.rounds:
        lines += [f"## Round {round_.number}, proposal `{round_.proposal_hash}`", "",
                  "| voter | lane | verdict | blocking | confidence | steelman |",
                  "|---|---|---|---|---|---|"]
        for vote in round_.votes:
            lines.append(
                f"| {_cell(vote.agent)} | {_cell(vote.lane)} | {vote.verdict} | "
                f"{'yes' if vote.blocking else 'no'} | {vote.confidence:.2f} | "
                f"{_cell(vote.steelman_against)} |")
        objections = [(v.agent, o) for v in round_.votes for o in v.objections]
        if objections:
            lines += ["", "### Objections"]
            lines += [f"- [{o.id}] ({agent}, {o.severity}) {_line(o.claim)} "
                      f"(evidence: {_line(o.evidence)})" for agent, o in objections]
        counters = [v for v in round_.votes if v.counter_proposal]
        if counters:
            lines += ["", "### Counter-proposals"]
            lines += [f"- {v.agent}: {_line(v.counter_proposal or '')}" for v in counters]
        lines.append("")
    if minutes.unresolved:
        lines += ["## Unresolved (escalated to human)"]
        lines += [f"- {_line(claim)}" for claim in minutes.unresolved]
    return "\n".join(lines)


def _cell(text: str) -> str:
    return _line(text).replace("|", "\\|")


def _line(text: str) -> str:
    """A model's answer on one line, so that its headings and lists do not become the page's."""
    return " ".join(text.split())


def _suffixes() -> Iterator[str]:
    yield ""
    yield from (f"-{number}" for number in itertools.count(2))


def _slug(topic: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")
