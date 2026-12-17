---
check: python -m pytest -q --ignore=tests/test_customers.py
---
# Count new customers per year

`customers_per_year(rows)` in `shop/report.py` takes dicts with a `since`, which is a
`datetime.date`, and returns a list of `(year, count)` pairs, the earliest year first. Years without
new customers are left out.
