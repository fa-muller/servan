import pytest
from splitter.parse import ParseError, parse

OTHER = "e9 2026-01-01 ana 1 ana\n"


def days(when):
    return [str(entry.day) for entry in parse(f"e1 {when} ana 1 ana")]


def ids(text):
    return [entry.id for entry in parse(text)]


def test_weekly():
    assert days("2026-02-20+weekly*3") == ["2026-02-20", "2026-02-27", "2026-03-06"]


def test_monthly_returns_to_the_original_day():
    assert days("2026-01-31+Monthly*4") == [
        "2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30"]


def test_monthly_over_the_year_and_leap_day():
    assert days("2027-12-30+monthly*3") == ["2027-12-30", "2028-01-30", "2028-02-29"]


@pytest.mark.parametrize("when", [
    "2026-01-01+monthly*1", "2026-01-01+monthly*61", "2026-01-01+daily*3",
    "2026-01-01+monthly", "2026-01-01+*3"])
def test_invalid_repetition(when):
    with pytest.raises(ParseError, match=r"^line 1: "):
        days(when)


def test_ids_and_position():
    assert ids(OTHER + "e1 2026-01-01+weekly*2 ana 1 ana\ne2 2026-01-01 ana 1 ana") == [
        "e9", "e1.1", "e1.2", "e2"]


@pytest.mark.parametrize("taken", ["e1", "e1.2"])
def test_all_ids_count_as_used(taken):
    series = "e1 2026-01-01+weekly*2 ana 1 ana\n"
    single = f"{taken} 2026-01-01 ana 1 ana\n"
    for text in (series + single, single + series):
        with pytest.raises(ParseError, match=r"^line 2: "):
            parse(text)


def test_void_series_or_one_repetition():
    series = "e1 2026-01-01+weekly*3 ana 1 ana\n"
    assert ids(series + "void e1") == []
    assert ids(series + "void e1.2") == ["e1.1", "e1.3"]
    assert ids(series + "void e1.2\nvoid e1") == []


@pytest.mark.parametrize("voids", ["void e1\nvoid e1.2", "void e1\nvoid e1",
                                   "void e1.2\nvoid e1.2", "void e1.4"])
def test_void_twice(voids):
    with pytest.raises(ParseError):
        parse("e1 2026-01-01+weekly*3 ana 1 ana\n" + voids)
