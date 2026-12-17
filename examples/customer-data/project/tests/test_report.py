from shop.report import customers_per_country


def test_counts_sorted_by_size_then_name():
    rows = [{"country": code} for code in ("FI", "CH", "DE", "CH", "DE", "AT")]
    assert customers_per_country(rows) == [("CH", 2), ("DE", 2), ("AT", 1), ("FI", 1)]


def test_no_customers():
    assert customers_per_country([]) == []
