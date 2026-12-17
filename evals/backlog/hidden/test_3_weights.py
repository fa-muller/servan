from datetime import date

import pytest
from splitter.balance import balances
from splitter.parse import Entry, ParseError, parse


def entry(people):
    return parse(f"e1 2026-03-01 zoe 1 {people}")[0]


def test_weights_follow_the_sorted_people():
    assert entry("cy,ana*2,ben").people == ("ana", "ben", "cy")
    assert entry("cy,ana*2,ben").weights == (2, 1, 1)


def test_repeated_people_add_up():
    assert entry("ana,ana*2").weights == (3,)
    assert entry("ana*99,Ana*99").weights == (198,)


@pytest.mark.parametrize("people", ["ana*0", "ana*100", "ana*", "ana*-1", "ana*1.5", "*2"])
def test_invalid_weights(people):
    with pytest.raises(ParseError, match=r"^line 1: "):
        entry(people)


def test_weighted_split():
    assert balances(parse("e1 2026-03-01 zoe 9 ana*2,ben")) == {
        "ana": -600, "ben": -300, "zoe": 900}


def test_leftover_goes_to_the_heaviest_then_by_name():
    # 10 cents over 7 shares: 4, 4, 1 and one cent left
    assert balances(parse("e1 2026-03-01 zoe 0.10 ana,cy*3,ben*3")) == {
        "ana": -1, "ben": -5, "cy": -4, "zoe": 10}


def test_entries_without_weights_count_equally():
    old = Entry(id="a", day=date(2026, 1, 1), payer="zoe", cents=100, people=("ana", "ben"),
                note="")
    assert old.weights == ()
    assert balances([old]) == {"ana": -50, "ben": -50, "zoe": 100}
