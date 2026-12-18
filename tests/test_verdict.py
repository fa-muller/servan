"""Reading what a failed check printed."""
import pytest

from servan.tasks import Verdict, read_failure

CARGO = ("test result: FAILED. 3 passed; 1 failed; 0 ignored\n\n"
         "test result: ok. 2 passed; 0 failed\n")


@pytest.mark.parametrize(("output", "passing"), [
    ("Tests:       1 failed, 2 passed, 3 total\n", 2),
    ("Tests:       3 failed, 3 total\n", 0),
    (" Test Files  1 failed (1)\n      Tests  1 failed | 2 passed (3)\n", 2),
    (" Test Files  1 failed (1)\n      Tests  3 failed (3)\n", 0),
    (CARGO, 5),
], ids=["jest", "jest, all failed", "vitest", "vitest, all failed", "cargo, two binaries"])
def test_passing_tests_are_counted_for_runners_with_one_summary_line(output, passing):
    verdict = read_failure(output)
    assert (verdict.passed, verdict.passing, verdict.output) == (False, passing, output)


@pytest.mark.parametrize("output", ["", "--- FAIL: TestX (0.00s)\nFAIL\n", "timed out after 600s",
                                    "no tests ran in 0.01s\n"])
def test_output_nobody_understands_has_no_count(output):
    assert read_failure(output).passing is None


def test_last_pytest_summary_is_the_one_that_counts():
    output = ("3 passed in 0.10s\n___ test_x ___\nprinted by the test: 9 passed in 0.50s\n"
              "==== short test summary info ====\nFAILED t.py::test_x\n"
              "1 failed, 7 passed in 0.20s\n")
    verdict = read_failure(output)
    assert verdict.passing == 7 and [failure.test for failure in verdict.failures] == ["test_x"]


def test_suite_that_does_not_load_counts_as_zero():
    assert read_failure("ImportError: x\n1 error in 0.10s\n").passing == 0


def test_fewer_passing_tests_are_worse():
    more, fewer = Verdict(False, passing=5), Verdict(False, passing=3)
    assert fewer.worse_than(more)
    assert not more.worse_than(fewer) and not more.worse_than(more)


def test_check_that_prints_no_count_is_worse_than_one_that_does():
    counted, uncounted = Verdict(False, passing=0), Verdict(False, "timed out after 600s")
    assert uncounted.worse_than(counted)
    assert not counted.worse_than(uncounted)
    assert not uncounted.worse_than(Verdict(False, "FAIL"))


def test_nothing_is_worse_than_a_check_that_passed():
    passed, failed = Verdict(True), Verdict(False, passing=5)
    assert failed.worse_than(passed) and Verdict(False).worse_than(passed)
    assert not passed.worse_than(failed) and not passed.worse_than(passed)
