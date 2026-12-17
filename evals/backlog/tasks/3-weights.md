# Weighted shares

In a ledger line a person can have a weight: `ana*2,ben` means that Ana pays two thirds. Weights are whole numbers from 1 to 99 and default to 1. If a person is listed more than once, their weights are added, so `ana,ana*2` is the same as `ana*3`. The sum may exceed 99.

`Entry` gets a field `weights: tuple[int, ...]` after `note`, in the same order as `people`. It defaults to an empty tuple, which means that everybody has weight 1, so entries can still be built without it. `parse` always fills it in.

`balances` uses the weights. Every person first pays `cents * weight // total_weight`. The cents that are left over go one each to the people with the largest weight first, and alphabetically between equal weights.
