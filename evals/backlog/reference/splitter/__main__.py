"""python -m splitter LEDGER"""
import argparse
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .balance import balances
from .parse import parse
from .settle import settle


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def rate(text):
    code, _, value = text.partition("=")
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise ValueError(f"invalid rate {text}") from None
    if len(code) != 3 or not code.isalpha() or not number.is_finite() or number <= 0:
        raise ValueError(f"invalid rate {text}")
    return code.upper(), value


def money(cents):
    return f"{'-' if cents < 0 else ''}{abs(cents) // 100}.{abs(cents) % 100:02}"


def say(line=""):
    sys.stdout.write(line + "\n")


def main():
    parser = Parser(prog="splitter")
    parser.add_argument("ledger")
    parser.add_argument("--rate", action="append", default=[])
    parser.add_argument("--until")
    try:
        args = parser.parse_args()
        entries = parse(Path(args.ledger).read_text(encoding="utf-8"))
        if args.until:
            until = date.fromisoformat(args.until)
            entries = [entry for entry in entries if entry.day <= until]
        result = balances(entries, dict(map(rate, args.rate)))
    except KeyError as exc:
        sys.stderr.write(f"error: no rate for {exc.args[0]}\n")
        return 2
    except (OSError, ValueError) as exc:
        sys.stderr.write("error: " + str(exc).replace("\n", " ") + "\n")
        return 2
    if result:
        width = max(map(len, result)) + 2
        amounts = {name: money(cents) for name, cents in result.items()}
        digits = max(map(len, amounts.values()))
        for name, amount in amounts.items():
            say(f"{name:<{width}}{amount:>{digits}}")
        say()
    transfers = settle(result)
    for transfer in transfers:
        say(f"{transfer.sender} -> {transfer.receiver} {money(transfer.cents)}")
    if not transfers:
        say("settled")
    return 0


sys.exit(main())
