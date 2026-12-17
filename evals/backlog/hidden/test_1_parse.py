from dataclasses import FrozenInstanceError
from datetime import date

import pytest
from splitter.parse import Entry, ParseError, parse


def test_all_fields():
    (entry,) = parse("e1 2026-03-01 ana 12.50 ana,ben,cy lunch at the lake")
    assert (entry.id, entry.day, entry.payer, entry.cents) == ("e1", date(2026, 3, 1), "ana", 1250)
    assert entry.people == ("ana", "ben", "cy")
    assert entry.note == "lunch at the lake"


def test_entry_is_frozen_dataclass():
    entry = Entry(id="a", day=date(2026, 1, 1), payer="a", cents=1, people=("a",), note="")
    with pytest.raises(FrozenInstanceError):
        entry.cents = 2


@pytest.mark.parametrize(("text", "cents"), [("12", 1200), ("12.5", 1250), ("0.01", 1)])
def test_amounts(text, cents):
    assert parse(f"e1 2026-03-01 ana {text} ana")[0].cents == cents


@pytest.mark.parametrize("text", ["0", "0.00", "-1", "1.234", "1.", "abc", "1,50"])
def test_invalid_amounts(text):
    with pytest.raises(ParseError):
        parse(f"e1 2026-03-01 ana {text} ana")


def test_names_are_lowered_sorted_unique_and_payer_may_be_absent():
    (entry,) = parse("e1  2026-03-01   Ana 1  Cy,BEN,cy")
    assert entry.payer == "ana" and entry.people == ("ben", "cy") and entry.note == ""


def test_comments_and_blank_lines():
    entries = parse("\n# note\n   # indented\ne1 2026-03-01 ana 1 ana drinks # two\n")
    assert [entry.note for entry in entries] == ["drinks # two"]


@pytest.mark.parametrize("line", [
    "e1 2026-03-01 ana 1", "e1 2026-02-30 ana 1 ana", "e1 01.03.2026 ana 1 ana"])
def test_error_names_the_line(line):
    with pytest.raises(ParseError, match=r"^line 3: "):
        parse(f"# head\n\n{line}")


def test_duplicate_id_is_reported_on_the_second_line():
    with pytest.raises(ValueError, match=r"^line 2: "):
        parse("e1 2026-03-01 ana 1 ana\ne1 2026-03-02 ben 1 ben")


def test_empty_text():
    assert parse("") == []
