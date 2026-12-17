# Corrections

A ledger line can cancel an earlier expense:

    void e1

`parse` leaves out the entry with that id. The line may carry a note after the id, which is ignored. The word `void` is case-insensitive, ids are case-sensitive. Because of this, `void` in any capitalization is not allowed as the id of an expense.

It is an error, reported as `ParseError` with the number of the void line, if the id has not been used on an earlier line or has already been voided. The id of a voided expense stays taken and cannot be used again.
