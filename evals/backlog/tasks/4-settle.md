# Settle up

`splitter/settle.py` has `settle(balances) -> list[Transfer]`. `Transfer` is a frozen dataclass with `sender: str`, `receiver: str` and `cents: int`.

The transfers bring every balance to zero. They are chosen step by step: the person who owes the most pays the person who is owed the most, as much as possible without overshooting either side. Ties are broken alphabetically, for senders and receivers alike. After each transfer the choice is made again with the updated balances. The list is in the order in which the transfers were chosen.

If the balances do not add up to zero, `settle` raises `ValueError`. The argument is not modified.
