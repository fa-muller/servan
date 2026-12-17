# Parse ledger lines

`splitter/parse.py` has `parse(text) -> list[Entry]`.

`Entry` is a frozen dataclass with the fields `id: str`, `day: datetime.date`, `payer: str`, `cents: int`, `people: tuple[str, ...]` and `note: str`.

Each line of the text is one expense:

    e1 2026-03-01 ana 12.50 ana,ben,cy lunch at the lake

The fields are separated by one or more spaces: id, ISO date, payer, amount, people who share the expense, and an optional note that runs to the end of the line. Names are case-insensitive and stored in lower case. People are stored sorted and without duplicates. The payer does not have to be among them. The amount has at most two decimals; `12`, `12.5` and `12.50` are all valid, and it must be greater than zero.

Blank lines are skipped, and so are lines whose first non-space character is `#`. A `#` later in a line is part of the note.

An invalid line raises `ParseError`, a subclass of `ValueError` in the same module, whose message starts with `line N: `, where N counts from 1 and includes skipped lines. Using an id twice is an error on the second line.
