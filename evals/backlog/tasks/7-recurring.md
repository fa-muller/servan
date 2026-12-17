# Recurring expenses

The date of an expense can be followed directly by a repetition: `2026-01-31+monthly*3` stands for three expenses, the first on 2026-01-31 and the others one and two months later. `weekly` works the same way with seven days. The count is from 2 to 60, and the unit is case-insensitive.

Monthly repetitions fall on the day of the first date. In months that are too short they fall on the last day of the month, and later months return to the original day: 31 January, 28 February, 31 March.

`parse` returns one entry per repetition, at the position of the line. Their ids are the id on the line followed by `.1`, `.2` and so on. These ids count as used, and so does the id on the line. `void` with the id on the line removes all repetitions, and `void e1.2` removes only that one. Voiding the whole series after voiding one of its repetitions is allowed and removes the rest; voiding a repetition after the whole series is an error.
