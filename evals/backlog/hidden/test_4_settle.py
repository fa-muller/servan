import pytest
from splitter.settle import Transfer, settle


def flat(balances):
    return [(t.sender, t.receiver, t.cents) for t in settle(balances)]


def test_single_transfer():
    assert settle({"ana": 5, "ben": -5}) == [Transfer(sender="ben", receiver="ana", cents=5)]


def test_largest_first():
    assert flat({"a": 70, "b": 30, "c": -60, "d": -40}) == [
        ("c", "a", 60), ("d", "b", 30), ("d", "a", 10)]


def test_ties_are_alphabetical():
    assert flat({"d": -5, "c": -5, "b": 5, "a": 5}) == [("c", "a", 5), ("d", "b", 5)]


def test_choice_is_made_again_after_each_transfer():
    # After the first transfer "a" still owes 40, less than "b" with 50.
    assert flat({"a": -100, "b": -50, "x": 60, "y": 55, "z": 35}) == [
        ("a", "x", 60), ("b", "y", 50), ("a", "z", 35), ("a", "y", 5)]


def test_nothing_to_do():
    assert settle({}) == [] and settle({"ana": 0}) == []


def test_unbalanced_input():
    with pytest.raises(ValueError):
        settle({"ana": 1})


def test_argument_is_left_alone():
    balances = {"ana": 5, "ben": -5}
    settle(balances)
    assert balances == {"ana": 5, "ben": -5}
