"""Markdown files with a head: task files and golden beads."""
import pytest

from servan.canary.agent_trial import DEFAULT_CHECK, parse_bead
from servan.errors import ConfigError
from servan.tasks import Task

HEAD = "---\nrole: data-engineer\ncheck: make a\n---\n# Title\n\nBody\n"
READERS = pytest.mark.parametrize("read", [Task.from_file, parse_bead], ids=["task", "bead"])


def test_byte_order_mark_does_not_hide_the_frontmatter(tmp_path):
    path = tmp_path / "t.md"
    path.write_bytes(b"\xef\xbb\xbf" + HEAD.encode())
    assert Task.from_file(path) == Task("t", "Title", "# Title\n\nBody", "data-engineer", "make a")
    assert parse_bead(path) == ("# Title\n\nBody", "make a")


@READERS
def test_file_that_is_not_utf8_says_how_to_save_it(tmp_path, read):
    path = tmp_path / "t.md"
    path.write_bytes(HEAD.encode("utf-16"))
    with pytest.raises(ConfigError, match="save it as UTF-8"):
        read(path)


@READERS
@pytest.mark.parametrize("text", ["---\nrole: tester\n", "---\nrole: tester\n----\n# Title\n"],
                         ids=["no closing line", "a longer rule"])
def test_frontmatter_without_its_closing_line_is_refused(tmp_path, read, text):
    path = tmp_path / "t.md"
    path.write_text(text)
    with pytest.raises(ConfigError, match="unterminated frontmatter"):
        read(path)


def test_empty_frontmatter_means_the_defaults(tmp_path):
    path = tmp_path / "t.md"
    path.write_text("---\n---\n# Title\n")
    assert Task.from_file(path) == Task("t", "Title", "# Title")
    assert parse_bead(path) == ("# Title", DEFAULT_CHECK)


def test_rule_in_the_text_does_not_end_the_task(tmp_path):
    path = tmp_path / "t.md"
    path.write_text("---\nrole: tester\n---\n# Title\n\n---\n\nMore\n")
    assert Task.from_file(path).body == "# Title\n\n---\n\nMore"


@READERS
@pytest.mark.parametrize("head", ["- a", "rol: typo", "check: [a", "check:\n  - a"],
                         ids=["a list", "unknown key", "broken YAML", "wrong type"])
def test_frontmatter_errors_fit_on_one_line(tmp_path, read, head):
    path = tmp_path / "t.md"
    path.write_text(f"---\n{head}\n---\n# Title\n")
    with pytest.raises(ConfigError, match="invalid frontmatter") as failure:
        read(path)
    assert "\n" not in str(failure.value)
