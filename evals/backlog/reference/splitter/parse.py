"""Reads the ledger format."""
import calendar
import re
from dataclasses import dataclass, replace
from datetime import date, timedelta

AMOUNT = re.compile(r"(\d+)(?:\.(\d{1,2}))?([A-Za-z]{3})?")
PERSON = re.compile(r"([^,*\s]+?)(?:\*(\d{1,2}))?")
WHEN = re.compile(r"(\d{4}-\d{2}-\d{2})(?:\+([A-Za-z]+)\*(\d+))?")


class ParseError(ValueError):
    pass


@dataclass(frozen=True)
class Entry:
    id: str
    day: date
    payer: str
    cents: int
    people: tuple[str, ...]
    note: str
    weights: tuple[int, ...] = ()
    currency: str = "CHF"


def parse(text):
    entries, series, voided = [], {}, set()
    used = set()
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            if stripped.split()[0].lower() == "void":
                _void(stripped.split(), series, voided)
                continue
            new = _expense(stripped)
            name = stripped.split()[0]
            ids = {name, *(entry.id for entry in new)}
            if ids & used:
                raise ValueError("id used twice")
        except ValueError as exc:
            raise ParseError(f"line {number}: {exc}") from exc
        used |= ids
        series[name] = [entry.id for entry in new]
        for entry in new:
            series.setdefault(entry.id, [entry.id])
        entries += new
    return [entry for entry in entries if entry.id not in voided]


def _void(words, series, voided):
    if len(words) < 2 or words[1] not in series:
        raise ValueError("void needs the id of an earlier expense")
    name = words[1]
    if name in voided or (all(item in voided for item in series[name]) and series[name] == [name]):
        raise ValueError(f"{name} is already void")
    voided |= {name, *series[name]}


def _expense(line):
    fields = line.split(None, 5)
    if len(fields) < 5:
        raise ValueError("expected id, date, payer, amount and people")
    name, when, payer, amount, people = fields[:5]
    note = fields[5].strip() if len(fields) > 5 else ""
    match = AMOUNT.fullmatch(amount)
    if not match:
        raise ValueError(f"invalid amount {amount}")
    cents = int(match[1]) * 100 + int((match[2] or "").ljust(2, "0"))
    if cents <= 0:
        raise ValueError("amount must be positive")
    weights = {}
    for item in people.lower().split(","):
        person = PERSON.fullmatch(item)
        if not person or (person[2] is not None and int(person[2]) < 1):
            raise ValueError(f"invalid person {item!r}")
        weights[person[1]] = weights.get(person[1], 0) + int(person[2] or 1)
    names = tuple(sorted(weights))
    first = Entry(name, date.min, payer.lower(), cents, names, note,
                  tuple(weights[n] for n in names), (match[3] or "CHF").upper())
    days = list(_days(when))
    if len(days) == 1:
        return [replace(first, day=days[0])]
    return [replace(first, id=f"{name}.{i}", day=day) for i, day in enumerate(days, 1)]


def _days(when):
    match = WHEN.fullmatch(when)
    if not match:
        raise ValueError(f"invalid date {when}")
    start = date.fromisoformat(match[1])
    if match[2] is None:
        yield start
        return
    unit, count = match[2].lower(), int(match[3])
    if unit not in ("weekly", "monthly") or not 2 <= count <= 60:
        raise ValueError(f"invalid repetition {when}")
    for step in range(count):
        if unit == "weekly":
            yield start + timedelta(weeks=step)
        else:
            year, month = divmod(start.year * 12 + start.month - 1 + step, 12)
            last = calendar.monthrange(year, month + 1)[1]
            yield date(year, month + 1, min(start.day, last))
