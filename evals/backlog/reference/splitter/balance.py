"""Who owes how much."""
from decimal import ROUND_HALF_UP, Decimal


def balances(entries, rates=None):
    totals = {}
    for entry in entries:
        cents = _convert(entry, rates or {})
        weights = entry.weights or (1,) * len(entry.people)
        shares = {person: cents * weight // sum(weights)
                  for person, weight in zip(entry.people, weights, strict=True)}
        order = sorted(zip(entry.people, weights, strict=True), key=lambda pw: (-pw[1], pw[0]))
        for person, _ in order[:cents - sum(shares.values())]:
            shares[person] += 1
        totals[entry.payer] = totals.get(entry.payer, 0) + cents
        for person, share in shares.items():
            totals[person] = totals.get(person, 0) - share
    return dict(sorted(totals.items()))


def _convert(entry, rates):
    if entry.currency == "CHF":
        return entry.cents
    if entry.currency not in rates:
        raise KeyError(entry.currency)
    value = Decimal(entry.cents) * Decimal(rates[entry.currency])
    return int(value.quantize(Decimal(1), ROUND_HALF_UP))
