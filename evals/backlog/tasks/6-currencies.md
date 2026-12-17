# Currencies

An amount can be followed directly by a currency code of three letters: `12.50EUR`. The code is case-insensitive and stored in upper case. `Entry` gets a field `currency: str` after `weights`, with the default `"CHF"`, which also applies to amounts without a code.

`balances(entries, rates=None)` converts everything to CHF. `rates` maps a currency code to the value of one unit in CHF, given as a string such as `"0.95"`, so that no precision is lost. An expense is converted before it is split, and rounded to whole cents with halves rounded up. CHF needs no rate, and a rate given for it is ignored. A missing rate raises `KeyError` with the currency code as its argument.
