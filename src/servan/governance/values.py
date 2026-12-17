"""Takes the values out of confidential files."""
from __future__ import annotations

import csv
import json
import re
from collections.abc import Iterator

DELIMITERS = ";,\t|"
_CELL = re.compile(r"[,;\t\n|\"'{}\[\]<>=]+")


def cells(rel: str, text: str, columns: tuple[str, ...]) -> Iterator[str]:
    """Values of the named columns. Without names, or without columns in the file, all of them."""
    if columns and rel.endswith((".csv", ".tsv")):
        yield from _table(text, columns)
    elif columns and rel.endswith((".json", ".jsonl", ".ndjson")):
        yield from _json(text, columns)
    else:
        yield from _CELL.split(text)


def _table(text: str, columns: tuple[str, ...]) -> Iterator[str]:
    header = text.partition("\n")[0]
    delimiter = max(DELIMITERS, key=header.count)
    for row in csv.DictReader(text.splitlines(), delimiter=delimiter):
        yield from (row.get(column) or "" for column in columns)


def _json(text: str, columns: tuple[str, ...]) -> Iterator[str]:
    try:
        documents = [json.loads(text)]
    except json.JSONDecodeError:
        documents = [json.loads(line) for line in text.splitlines() if line.startswith(("{", "["))]
    while documents:
        item = documents.pop()
        if isinstance(item, dict):
            yield from (str(item[column]) for column in columns
                        if column in item and not isinstance(item[column], dict | list))
            documents += item.values()
        elif isinstance(item, list):
            documents += item
