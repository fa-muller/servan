"""Ranking and shortening the files a model gets."""
from servan.context import changed_definitions, outline
from servan.context.relevance import imports, rank

TWO_CLASSES = ("class TestA:\n    def test_empty(self):\n        assert f([]) == 0\n"
               "class TestB:\n    def test_empty(self):\n        assert g([]) == 0\n")


def test_change_to_a_method_is_seen_despite_a_namesake_in_another_class():
    gutted = TWO_CLASSES.replace("assert f([]) == 0", "assert True")
    assert changed_definitions(TWO_CLASSES, gutted) == {"TestA.test_empty"}
    assert changed_definitions(TWO_CLASSES, TWO_CLASSES) == frozenset()


def test_changed_and_removed_functions_are_named_plainly():
    old = "def a():\n    return 1\n\ndef b():\n    return 2\n\ndef c():\n    return 3\n"
    assert changed_definitions(old, "def a():\n    return 1\n\ndef b():\n    return 0\n") == {
        "b", "c"}


def test_outline_shows_a_definition_on_one_line_once():
    source = ("@cache\ndef one(): return 1\n\nclass Empty: pass\n\n"
              "def two(a,\n        b):\n    return a + b\n")
    assert outline("a.py", source) == (
        "@cache\ndef one(): return 1\nclass Empty: pass\ndef two(a,\n        b):\n    ...")


def test_outline_leaves_docstrings_out():
    source = '"""About."""\nLIMIT = 3\n\ndef add(a, b):\n    """Adds."""\n    return a + b\n'
    assert outline("a.py", source) == "LIMIT = 3\ndef add(a, b):\n    ..."


def test_path_in_a_windows_traceback_counts_as_named():
    files = {"src/pkg/core.py": "", "src/pkg/other.py": ""}
    assert rank(files, "Fix the totals", "src\\pkg\\other.py:2: KeyError")[0] == "src/pkg/other.py"


def test_imports_in_brackets_and_several_in_one_statement_are_followed():
    test = ("from pkg.core import (\n    f,  # the function\n    g as h,\n)\n"
            "from pkg import (\n    util,\n)\nimport pkg.a, pkg.b as b\n")
    files = {"src/pkg/__init__.py": "", "src/pkg/core.py": "", "src/pkg/util.py": "",
             "src/pkg/a.py": "", "src/pkg/b.py": "", "src/pkg/unused.py": "",
             "tests/test_core.py": test}
    assert imports("tests/test_core.py", files) == {
        "src/pkg/__init__.py", "src/pkg/core.py", "src/pkg/util.py", "src/pkg/a.py",
        "src/pkg/b.py"}


def test_file_counts_as_named_only_by_its_whole_name():
    files = dict.fromkeys(("a.py", "data.py", "io.py", "studio.py"), "")
    assert rank(files, "Change data.py and studio.py.", "")[:2] == ["data.py", "studio.py"]
    nested = {"aaa.py": "", "src/pkg/data.py": ""}
    assert rank(nested, "The bug is in pkg/data.py:3", "")[0] == "src/pkg/data.py"
