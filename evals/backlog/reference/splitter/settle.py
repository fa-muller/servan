"""Turns balances into payments."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Transfer:
    sender: str
    receiver: str
    cents: int


def settle(balances):
    if sum(balances.values()):
        raise ValueError("balances do not add up to zero")
    left = dict(balances)
    transfers = []
    while any(left.values()):
        sender = min(left, key=lambda name: (left[name], name))
        receiver = min(left, key=lambda name: (-left[name], name))
        cents = min(-left[sender], left[receiver])
        left[sender] += cents
        left[receiver] -= cents
        transfers.append(Transfer(sender, receiver, cents))
    return transfers
