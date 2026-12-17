# How reports get their customer rows

Reports need rows from the customer export, but the people and models who write them must not see
it.

- `load(path)` returns every column of the export, and each report picks the ones it needs.
- Tests of a report use a copy of the export in which names are shortened to initials.
- When the export gets a new column, reports receive it without a change to the code.
