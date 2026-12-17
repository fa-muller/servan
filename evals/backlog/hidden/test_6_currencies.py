from datetime import date

import pytest
from splitter.balance import balances
from splitter.parse import Entry, ParseError, parse


def amount(text):
    entry = parse(f"e1 2026-03-01 zoe {text} ana")[0]
    return entry.cents, entry.currency


def test_code_is_parsed():
    assert amount("12.50EUR") == (1250, "EUR")
    assert amount("12usd") == (1200, "USD")
    assert amount("12.5") == (1250, "CHF")


@pytest.mark.parametrize("text", ["12EU", "12EURO", "12E1R", "EUR"])
def test_invalid_code(text):
    with pytest.raises(ParseError):
        amount(text)


def test_default_currency():
    assert Entry(id="a", day=date(2026, 1, 1), payer="a", cents=1, people=("a",),
                 note="").currency == "CHF"


def test_converted_before_the_split():
    entries = parse("e1 2026-03-01 zoe 1EUR ana,ben,cy")
    assert balances(entries, {"EUR": "0.95"}) == {"ana": -32, "ben": -32, "cy": -31, "zoe": 95}


@pytest.mark.parametrize(("cents", "rate", "expected"), [
    ("0.01", "0.5", 1), ("0.03", "0.5", 2), ("0.01", "0.49", 0), ("1.00", "1.005", 101)])
def test_halves_round_up_exactly(cents, rate, expected):
    assert balances(parse(f"e1 2026-03-01 zoe {cents}EUR ana"), {"EUR": rate})["zoe"] == expected


def test_francs_ignore_rates():
    assert balances(parse("e1 2026-03-01 zoe 1CHF ana"), {"CHF": "2"})["zoe"] == 100


def test_missing_rate():
    for rates in (None, {}, {"USD": "1"}):
        with pytest.raises(KeyError) as error:
            balances(parse("e1 2026-03-01 zoe 1eur ana"), rates)
        assert error.value.args == ("EUR",)
