"""What the loop tells the agents. The role files carry the general rules."""
from __future__ import annotations

from .task import Task

OUTPUT_LIMIT = 6_000


def tester_prompt(task: Task, check: str, problem: str | None) -> str:
    text = (f"Write the tests for this task before anybody implements it.\n\n{_task(task)}\n\n"
            f"The project is checked with `{check}`, and it passes at the moment. Add tests that "
            "fail until the task is done and that follow from the task's wording alone. Cover "
            "the edge cases it mentions. Test behaviour through the interface the task names, "
            "not details it leaves open. Change test files only and do not commit.")
    return f"{text}\n\nYour last attempt was not usable: {problem}" if problem else text


def engineer_prompt(task: Task, check: str, failure: str | None) -> str:
    text = (f"Implement this task completely.\n\n{_task(task)}\n\n"
            f"You are done when `{check}` passes. Run it yourself before you finish. The tests "
            "may not cover everything the task asks for, so work from the task and treat the "
            "tests as a minimum. Existing test files are restored before your work is judged, so "
            "changing them has no effect. Do not commit.")
    if failure is None:
        return text
    return (f"{text}\n\nAn earlier attempt is in the working tree and does not pass yet. Find the "
            f"cause before you change anything; start over if the approach is wrong.\n\n"
            f"Output of `{check}`:\n```\n{tail(failure)}\n```")


def tail(output: str) -> str:
    """The end of a log is where test runners put the summary."""
    return output if len(output) <= OUTPUT_LIMIT else f"[...]\n{output[-OUTPUT_LIMIT:]}"


def _task(task: Task) -> str:
    return f"<task>\n{task.title}\n\n{task.body}\n</task>" if task.body != task.title else task.body
