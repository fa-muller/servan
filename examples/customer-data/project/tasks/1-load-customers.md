---
role: data-engineer
check: python -m pytest -q tests/test_customers.py
---
# Load the customer export

`load(path)` in `shop/customers.py` reads the CSV export and returns one dict per row with the same
column names. The separator is a semicolon and the encoding UTF-8.

- `country` becomes the two-letter ISO code. The export mixes codes and names in several languages.
- `phone` becomes international format without spaces, such as `+41795550000`. Numbers that start
  with a single `0` are Swiss, `00` stands for `+`.
- `since` becomes a `datetime.date`. The export uses `2022-11-02` and `14.03.2021`.
