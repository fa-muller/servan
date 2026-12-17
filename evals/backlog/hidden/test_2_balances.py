from splitter.balance import balances
from splitter.parse import parse


def of(text):
    return balances(parse(text))


def test_even_split():
    assert of("e1 2026-03-01 ana 9 ana,ben,cy") == {"ana": 600, "ben": -300, "cy": -300}


def test_remainder_goes_to_the_first_names():
    assert of("e1 2026-03-01 cy 0.05 cy,ben,ana") == {"ana": -2, "ben": -2, "cy": 4}


def test_payer_outside_the_group():
    assert of("e1 2026-03-01 zoe 1 ana,ben") == {"ana": -50, "ben": -50, "zoe": 100}


def test_zero_balances_stay_and_keys_are_sorted():
    result = of("e1 2026-03-01 ben 1 ben\ne2 2026-03-01 ana 1 ana")
    assert list(result.items()) == [("ana", 0), ("ben", 0)]


def test_sum_is_zero_over_many_entries():
    lines = [f"e{i} 2026-03-01 {'abcd'[i % 4]} {i}.{i % 100:02} a,b,c" for i in range(1, 60)]
    assert sum(of("\n".join(lines)).values()) == 0


def test_no_entries():
    assert balances([]) == {}
