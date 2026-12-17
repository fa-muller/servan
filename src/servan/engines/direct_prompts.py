"""The wording of the direct engine. Short, because small models follow few rules at a time."""
from __future__ import annotations

from ..context import ContextPack, estimate_tokens
from ..context.tokens import CHARS_PER_TOKEN
from ..governance import Role
from .base import Assignment

WHOLE_FILE_LINES = 300

ANSWER_FORMAT = """\
# Answer now

Start with `FILE:` and send each file you change completely, like this:

FILE: path/to/file.py
```python
the whole file
```

For a file that is marked as long, send only the changed places:

EDIT: path/to/long_file.py
<<<<<<< SEARCH
lines copied exactly from the file
=======
the new lines
>>>>>>> REPLACE

No explanation, no analysis and no checking by hand. The tests run right after your answer, and
you will see what they say."""

DIAGNOSE = """\
# Explain the failure

Do not write code yet. Follow the input of the failing test through the present code, step by step,
until you reach the line where the result goes wrong. Then say what has to change there, and why
the last attempts did not help. At most ten sentences."""

RECONSIDER = """\
# Is the test right?

You wrote the failing test, and several attempts to satisfy it did not succeed. Find the sentence
of the task that the expected value follows from, and work the value out again from that sentence.
If the test is right, answer only with the word COMPLETE. If the value is wrong, correct it. If no
sentence of the task demands it, delete this test. Leave all other tests as they are."""

REVIEW = """\
# Last check

The tests pass, but they do not cover everything. Go through the task sentence by sentence and
compare it with the code: limits, invalid input, exact messages, order, empty and unusual values.
If everything is there, answer only with the word COMPLETE. Otherwise fix what is missing."""

_ROLES = {
    Role.ENGINEER: "You are a careful programmer. You change a project so that its tests pass and "
                   "the task is fulfilled. Keep the names and signatures that exist. Write "
                   "simple, complete code without placeholders. Tests are read-only.",
    Role.TESTER: "You write tests for a task that nobody has implemented yet. Take every expected "
                 "value from the task, and leave out what it does not specify. Write few, short "
                 "tests, one behaviour each. Do not implement the task.",
}


def system_text(role: Role) -> str:
    return _ROLES[role]


def task_text(assignment: Assignment) -> str:
    task = assignment.task
    body = task.body if task.body.startswith(("#", task.title)) else f"{task.title}\n\n{task.body}"
    return f"# Task\n\n{body}\n\nThe project is checked with `{assignment.check}`."


def files_text(pack: ContextPack) -> str:
    parts = []
    for file in pack.files:
        marks = ["you may change it" if file.editable else "read-only"]
        if not file.complete:
            marks.append("shortened, long: use EDIT")
        elif file.editable and file.text.count("\n") > WHOLE_FILE_LINES:
            marks.append("long: use EDIT")
        parts.append(f"## {file.path} ({', '.join(marks)})\n\n```\n{file.text.rstrip()}\n```")
    if pack.others:
        parts.append("Other files: " + ", ".join(pack.others))
    return "# Files\n\n" + "\n\n".join(parts) if parts else ""


def failure_text(assignment: Assignment, budget: int) -> str:
    """One failure at a time. Small models fix one thing well and five things badly."""
    parts = [f"# Your last answer\n\n{assignment.note}"] if assignment.note else []
    verdict = assignment.verdict
    if verdict.failures:
        first = verdict.failures[0]
        text = f"`{first.test}` fails:\n\n```\n{_clip(first.text, budget)}\n```"
        if len(verdict.failures) > 1:
            names = ", ".join(failure.test for failure in verdict.failures[1:9])
            text += (f"\n\n{len(verdict.failures)} tests fail in total. Fix the first one without "
                     f"breaking others. Also failing: {names}")
        parts.append(f"# What fails now\n\n{text}")
    elif verdict.output and not verdict.passed:
        parts.append(f"# What fails now\n\n```\n{_clip(verdict.output, budget)}\n```")
    return "\n\n".join(parts)


def _clip(text: str, budget: int) -> str:
    """Keep the start, where the test is, and the end, where the error is."""
    if estimate_tokens(text) <= budget:
        return text.strip("\n")
    half = budget * CHARS_PER_TOKEN // 2
    return f"{text[:half]}\n[...]\n{text[-half:]}".strip("\n")
