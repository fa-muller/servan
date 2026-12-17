---
check: python -m pytest -q tests/test_report.py
---
# Count customers per country

`customers_per_country(rows)` in `shop/report.py` takes dicts with a `country` and returns a list of
`(country, count)` pairs, the largest count first and equal counts in alphabetical order.
