import re
from datetime import date

import pytest
from shop.customers import load


@pytest.fixture
def rows():
    return load("data/customers.csv")


def test_every_row_is_loaded(rows):
    with open("data/customers.csv", encoding="utf-8") as handle:
        assert len(rows) == sum(1 for line in handle if line.strip()) - 1


def test_countries_are_iso_codes(rows):
    assert [row["country"] for row in rows if not re.fullmatch("[A-Z]{2}", row["country"])] == []


def test_phones_are_international(rows):
    phone = re.compile(r"\+[1-9][0-9]{7,14}")
    assert [row["phone"] for row in rows if not phone.fullmatch(row["phone"])] == []


def test_dates_are_dates(rows):
    assert [row["since"] for row in rows if not isinstance(row["since"], date)] == []
