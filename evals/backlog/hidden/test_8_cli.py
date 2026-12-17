import subprocess
import sys

import pytest

LEDGER = ("e1 2026-03-01 ana 18.75 ana,ben,cy lunch\n"
          "e2 2026-03-02 ben 4.00 ana,ben taxi\n")


@pytest.fixture
def run(tmp_path):
    def call(text, *args):
        path = tmp_path / "ledger.txt"
        if text is not None:
            path.write_text(text, encoding="utf-8")
        return subprocess.run([sys.executable, "-m", "splitter", str(path), *args],
                              capture_output=True, encoding="utf-8", check=False)
    return call


def assert_error(result):
    assert result.returncode == 2 and result.stdout == ""
    assert result.stderr.startswith("error: ") and result.stderr.count("\n") == 1


def test_balances_and_transfers(run):
    result = run(LEDGER)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout == ("ana  10.50\nben  -4.25\ncy   -6.25\n\n"
                             "cy -> ana 6.25\nben -> ana 4.25\n")


def test_small_amounts_and_width(run):
    result = run("e1 2026-03-01 christopher 0.05 bo\n")
    assert result.stdout == "bo           -0.05\nchristopher   0.05\n\nbo -> christopher 0.05\n"


def test_settled(run):
    assert run("e1 2026-03-01 ana 1 ana\n").stdout == "ana  0.00\n\nsettled\n"


def test_empty_ledger(run):
    result = run("# nothing yet\n")
    assert result.returncode == 0 and result.stdout == "settled\n"


def test_until_is_inclusive(run):
    assert run(LEDGER, "--until", "2026-03-01").stdout.startswith("ana  12.50\n")


def test_rates(run):
    text = "e1 2026-03-01 ana 1EUR ben\ne2 2026-03-01 ana 1USD ben\n"
    result = run(text, "--rate", "EUR=0.95", "--rate", "USD=0.80")
    assert result.stdout == "ana   1.75\nben  -1.75\n\nben -> ana 1.75\n"


def test_missing_file_and_bad_ledger(run):
    assert_error(run(None))
    result = run("e1 nonsense\n")
    assert_error(result)
    assert "line 1" in result.stderr


@pytest.mark.parametrize("args", [(), ("--rate", "EUR"), ("--rate", "EUR=abc"),
                                  ("--rate", "EUR=1", "--until", "31.03.2026")])
def test_bad_arguments(run, args):
    assert_error(run("e1 2026-03-01 ana 1EUR ben\n", *args))
