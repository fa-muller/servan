# Command line

`python -m splitter LEDGER` reads a ledger file (UTF-8) and prints the balances, one line per person:

    ana  12.50
    ben  -8.35
    cy   -4.15

Names are padded with spaces to the length of the longest name plus two, and amounts are right-aligned to the width of the widest amount. Then follow an empty line and one line per transfer from `settle`, such as `ben -> ana 8.35`. If nobody owes anything, the line `settled` takes the place of the transfers. An empty ledger prints only `settled`, without an empty line before it.

`--rate EUR=0.95` sets an exchange rate and can be repeated. `--until 2026-03-31` ignores expenses after that day.

Errors go to standard error as a single line that starts with `error: `, and the exit status is 2. This covers a missing file, a ledger that cannot be parsed, a missing or malformed rate and an invalid date. On success the exit status is 0 and standard error is empty.
