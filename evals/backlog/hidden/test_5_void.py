import pytest
from splitter.parse import ParseError, parse

E1 = "e1 2026-03-01 ana 1 ana\n"
E2 = "e2 2026-03-01 ana 1 ana\n"


def ids(text):
    return [entry.id for entry in parse(text)]


def test_voided_entry_is_left_out():
    assert ids(E1 + E2 + "void e1") == ["e2"]


def test_note_and_case():
    assert ids(E1 + E2 + "VOID e1 entered twice") == ["e2"]


@pytest.mark.parametrize("text", [
    E1 + "void e9", "void e1\n" + E1, E1 + "void E1", E1 + "void"])
def test_unknown_id(text):
    with pytest.raises(ParseError):
        parse(text)


def test_error_has_the_number_of_the_void_line():
    with pytest.raises(ParseError, match=r"^line 3: "):
        parse(E1 + "void e1\nvoid e1")


def test_voided_id_stays_taken():
    with pytest.raises(ParseError, match=r"^line 3: "):
        parse(E1 + "void e1\n" + E1)


@pytest.mark.parametrize("word", ["void", "Void"])
def test_void_is_not_an_id(word):
    with pytest.raises(ParseError):
        parse(f"{word} 2026-03-01 ana 1 ana")
