"""Finds values from confidential files in other text.

Withholding a file is not enough: a failing test prints the row it stumbled over. The redactor
knows the values of the confidential files and removes them from whatever leaves the cleared roles.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator

MASK = "[confidential]"
MIN_LENGTH = 4
MIN_DIGITS = 7
_WORD = re.compile(r"\w+")


class Redactor:
    """Masking is generous, refusing a file is not.

    Any value and any longer word in it gets masked, unless it occurs in the public files of the
    project and so gives nothing away. `identifies` looks for what points to a person: full
    values of several words, addresses, long numbers and mixed ids. With named columns every word
    in them counts. Otherwise code could not even map `Schweiz` to `CH`.
    """

    def __init__(self, values: Iterable[str], public: Iterable[str],
                 columns_are_identifying: bool = False) -> None:
        known = {word for text in public for word in _WORD.findall(text.lower())}
        self._masked: dict[str, set[str]] = defaultdict(set)
        self._identifying: dict[str, set[str]] = defaultdict(set)
        for value in values:
            for part in _parts(value.lower()):
                words = _WORD.findall(part)
                if set(words) <= known:
                    continue
                self._masked[words[0]].add(part)
                if columns_are_identifying or _points_to_a_person(part, words):
                    self._identifying[words[0]].add(part)

    def redact(self, text: str) -> str:
        parts, position = [], 0
        for start, end in _find(text, self._masked):
            parts += [text[position:start], MASK]
            position = end
        return "".join([*parts, text[position:]])

    def identifies(self, text: str) -> bool:
        return next(_find(text, self._identifying), None) is not None


def _points_to_a_person(part: str, words: list[str]) -> bool:
    digits = sum(character.isdigit() for character in part)
    letters = any(character.isalpha() for character in part)
    several_names = len(words) > 1 and all(word.isalpha() for word in words)
    return "@" in part or digits >= MIN_DIGITS or (digits >= MIN_LENGTH and letters) \
        or several_names


def _parts(value: str) -> Iterator[str]:
    """The value itself and the longer words in it. Short numbers would match everywhere."""
    words = list(_WORD.finditer(value))
    if not words:
        return
    whole = value[words[0].start():].rstrip()
    if len(whole) >= MIN_LENGTH and not (whole.isdigit() and len(whole) < MIN_DIGITS):
        yield whole
    yield from (word[0] for word in words
                if len(word[0]) >= MIN_LENGTH and not word[0].isdigit() and word[0] != whole)


def _find(text: str, values: dict[str, set[str]]) -> Iterator[tuple[int, int]]:
    if not values:
        return
    lower, position = text.lower(), 0
    for word in _WORD.finditer(lower):
        if word.start() < position:
            continue
        lengths = [len(value) for value in values.get(word[0], ())
                   if lower.startswith(value, word.start())]
        if lengths:
            position = word.start() + max(lengths)
            yield word.start(), position
