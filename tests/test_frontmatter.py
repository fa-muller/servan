"""Markdown files with a head: how it is split and written, and what task files make of it."""
from datetime import date

import pytest
import yaml

from servan import frontmatter
from servan.canary.agent_trial import DEFAULT_CHECK, parse_bead
from servan.errors import ConfigError
from servan.tasks import Task

HEAD = "---\nrole: data-engineer\ncheck: make a\n---\n# Title\n\nBody\n"
READERS = pytest.mark.parametrize("read", [Task.from_file, parse_bead], ids=["task", "bead"])


@pytest.mark.parametrize("text", [
    "---\na: 1\n---\nbody\n", "---\na: 1\n---", "---\n---\nbody", "---\na: 1\n--- \n\n---\nrule\n"])
def test_text_with_a_head_is_put_together_again_as_it_was(text):
    document = frontmatter.split(text)
    assert document.head is not None
    assert document.with_head(document.head) + document.body == text


def test_text_without_a_head_is_all_body():
    for text in ("", "just text\n", "----\nfour dashes are a rule\n", "text\n---\nlater\n"):
        document = frontmatter.split(text)
        assert (document.head, document.body, document.fields()) == (None, text, {})


@pytest.mark.parametrize("title", ["Status", "Write 1 to answer.txt", "Council: customer rows",
                                   "true", "No", "12 reports", 'She said "no" # twice',
                                   "- a list?", "Zürich & Genève", "Zürich und Genève", " padded "])
def test_page_head_holds_any_title_and_quotes_only_where_yaml_needs_it(title):
    lines = frontmatter.page_head("meeting", title, date(2026, 8, 7))
    document = frontmatter.split("\n".join([*lines, "", "# Text"]))
    assert document.fields() == {"type": "meeting", "title": title,
                                 "timestamp": date(2026, 8, 7), "status": "current"}
    assert document.fields() == yaml.safe_load("\n".join(lines[1:-1]))
    quoted = lines[2].startswith('title: "')
    assert quoted != (title in ("Status", "Write 1 to answer.txt", "Zürich und Genève"))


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
    with pytest.raises(ConfigError, match=r"invalid frontmatter: opened .* never closed"):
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
