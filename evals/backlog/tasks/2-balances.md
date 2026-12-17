# Compute balances

`splitter/balance.py` has `balances(entries) -> dict[str, int]`, which maps every person who appears in an entry, as payer or participant, to a balance in cents. Positive means the others owe them money. People with a balance of zero are included, and the keys are in alphabetical order.

Each expense is split equally between its people. If the amount does not divide evenly, the first people in alphabetical order each pay one cent more until the remainder is used up. The balances always add up to zero.
